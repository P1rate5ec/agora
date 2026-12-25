import 'dart:convert';
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';
import 'package:share_plus/share_plus.dart';

import '../api/account_controls.dart' show SignOutResult;
import '../api/mvp_models.dart';
import '../auth/device_wipe.dart';
import '../auth/reauth.dart';
import '../services.dart';
import '../widgets/loader.dart';
import 'about.dart';
import 'feed_settings.dart';
import 'notification_settings.dart';
import 'policy.dart';
import 'privacy.dart';
import 'safety.dart';
import 'security.dart';
import 'support.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/errors.dart';
import '../widgets/parts.dart';

export 'notification_settings.dart' show NotificationPrefsScreen;
export 'privacy.dart' show VisibilityScreen, fieldLabel;

/// Settings: per-field visibility, AI opt-in, notification preferences,
/// data export, delete account, sign out, policy and About.
class SettingsScreen extends StatelessWidget {
  const SettingsScreen({super.key});

  void _go(BuildContext context, Widget w) =>
    Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => w));

  @override
  Widget build(BuildContext context) {
    final s = AgoraScope.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Settings')),
      body: ListView(children: [
        ListTile(key: const Key('privacy'), leading: const AgoraGlyph('conceal'), title: const Text('Privacy'),
          subtitle: const Text('Who can find you, and what they see of your activity'),
          onTap: () => _go(context, const PrivacyScreen())),
        ListTile(leading: const AgoraGlyph('private'), title: const Text('Profile visibility'),
          subtitle: const Text('Who sees each field'), onTap: () => _go(context, const VisibilityScreen())),
        ListTile(key: const Key('feed-settings'), leading: const AgoraGlyph('voice'), title: const Text('Home feed'),
          subtitle: const Text('What Home opens on and what For you may use'),
          onTap: () => _go(context, const FeedSettingsScreen())),
        ListTile(leading: const AgoraGlyph('know'), title: const Text('AI features'),
          subtitle: const Text('Opt in or out'), onTap: () => _go(context, const AiSettingsScreen())),
        ListTile(leading: const AgoraGlyph('bell'), title: const Text('Notifications'),
          subtitle: const Text('What reaches you, quiet hours, pause and e-mail'),
          onTap: () => _go(context, const NotificationPrefsScreen())),
        ListTile(key: const Key('safety'), leading: const AgoraGlyph('block'), title: const Text('Safety'),
          subtitle: const Text('Who can reach you, blocked and muted people, muted words, your reports'),
          onTap: () => _go(context, const SafetyScreen())),
        ListTile(key: const Key('security'), leading: const AgoraGlyph('protect'), title: const Text('Security'),
          subtitle: const Text('Password, two-step sign-in, passkeys and recovery codes'),
          onTap: () => _go(context, const SecurityScreen())),
        ListTile(key: const Key('sessions'), leading: const AgoraGlyph('key'),
          title: const Text('Where you are signed in'),
          subtitle: const Text('See your sessions and end any you do not recognise'),
          onTap: () => _go(context, const SessionsScreen())),
        const Divider(),
        ListTile(key: const Key('export-data'), leading: const AgoraGlyph('record'),
          title: const Text('Export my data'),
          subtitle: const Text('A copy of everything Agora holds about you, as a file'),
          onTap: () => exportMyData(context, s)),
        ListTile(key: const Key('take-a-break'), leading: const AgoraGlyph('quiet'),
          title: const Text('Take a break'),
          subtitle: const Text('Hide your account without deleting anything'),
          onTap: () => confirmTakeABreak(context)),
        ListTile(leading: const AgoraGlyph('erase'), title: const Text('Delete my account'),
          textColor: Theme.of(context).colorScheme.error, iconColor: Theme.of(context).colorScheme.error,
          onTap: () => confirmDeleteAccount(context)),
        const Divider(),
        ListTile(leading: const AgoraGlyph('rule'), title: const Text('Community rules and safety contact'),
          onTap: () => _go(context, const ModerationPolicyScreen())),
        ListTile(key: const Key('support'), leading: const AgoraGlyph('receive'),
          title: const Text('Help and support'),
          subtitle: const Text('Help pages, Terms, Privacy, and messages to the team'),
          onTap: () => _go(context, const SupportScreen())),
        ListTile(leading: const AgoraGlyph('help'), title: const Text('About Agora'),
          onTap: () => _go(context, const AboutAgoraScreen())),
        ListTile(key: const Key('sign-out'), leading: const AgoraGlyph('withdraw'), title: const Text('Sign out'),
          subtitle: const Text('Removes your chats and feed from this phone; your vault key stays unless you ask'),
          onTap: () => _signOut(context)),
        ListTile(key: const Key('sign-out-everywhere'), leading: const AgoraGlyph('protect'),
          title: const Text('Sign out everywhere'),
          subtitle: const Text('Ends your sign-in on every device, then signs out here'),
          onTap: () => _signOut(context, everywhere: true)),
      ]));
  }
}

/// Export (Settings): asks first, then hands the file to the system share sheet (Save to Files, AirDrop...).
/// Never the clipboard: other apps can read it, and one stray tap used to copy everything there.
Future<void> exportMyData(BuildContext context, AgoraServices s) async {
  final ok = await showDialog<bool>(context: context, builder: (c) => AlertDialog(
    title: const Text('Export your data?'),
    content: const Text('Agora prepares a file with your profile, requests, groups, posts and settings. '
      'You choose where to save or send it. Keep it somewhere private.'),
    actions: [
      TextButton(onPressed: () => Navigator.pop(c), child: const Text('Cancel')),
      FilledButton(key: const Key('confirm-export'), onPressed: () => Navigator.pop(c, true),
        child: const Text('Export')),
    ]));
  if (ok != true || !context.mounted) return;
  final box = context.findRenderObject() as RenderBox?;
  final origin = box == null ? null : box.localToGlobal(Offset.zero) & box.size;
  try {
    // The server wants a recent sign-in for this (account/router.py): ask, sign in in the browser, go on.
    final data = await withRecentSignIn(context, s.agora.exportMyData, why: 'download all your data');
    if (data == null) return;
    final bytes = utf8.encode(const JsonEncoder.withIndent('  ').convert(data));
    final day = DateTime.now().toIso8601String().substring(0, 10);
    final name = 'agora-export-$day.json';
    await SharePlus.instance.share(ShareParams(
      files: [XFile.fromData(Uint8List.fromList(bytes), mimeType: 'application/json', name: name)],
      fileNameOverrides: [name], sharePositionOrigin: origin));
  } catch (e) {
    if (context.mounted) showAgoraError(context, e, doing: 'export your data');
  }
}

/// Signs out and wipes this member's data from the phone (auth/device_wipe.dart), after a confirmation that
/// says what stays: the vault key is kept for this member's next sign-in unless they tick "remove". With
/// [everywhere], the server ends the sessions first; if that fails nothing changes here, and afterwards the member
/// reads the server's own account of what ended and what may still be open.
Future<void> _signOut(BuildContext context, {bool everywhere = false}) async {
  final s = AgoraScope.of(context);
  final nav = Navigator.of(context);
  final secure = await hasSecureMessages(s);
  if (!context.mounted) return;
  final choice = await confirmSignOut(context, everywhere: everywhere, secureMessages: secure);
  if (choice == null || !context.mounted) return;
  final SignOutResult? result;
  try {
    result = await signOutAndWipe(s, everywhere: everywhere, removeVaultKey: choice.vaultKey,
      eraseSecureMessages: choice.secureMessages);
  } catch (e) {
    if (context.mounted) showAgoraError(context, e, doing: 'sign out everywhere');
    return;
  }
  if (!nav.mounted) return;
  nav.popUntil((r) => r.isFirst);
  if (result != null) await showSignOutResult(nav.context, result);
}

/// Stays until it is read: a part that is still open is something the member may have to act on.
Future<void> showSignOutResult(BuildContext context, SignOutResult r) => showDialog<void>(context: context,
  builder: (c) => AlertDialog(key: const Key('sign-out-result'),
    title: Text(r.complete ? 'Signed out everywhere'
      : r.stillOpen.isEmpty ? 'Signed out on this phone' : 'Not everything is signed out yet'),
    content: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(r.message),
        for (final part in r.stillOpen) Padding(padding: const EdgeInsets.only(top: 12), child: Text(part)),
      ])),
    actions: [FilledButton(onPressed: () => Navigator.pop(c), child: const Text('OK'))]));

const signOutKeepsKeyText = 'Your chats, feed and saved calls are removed from this phone. Your vault key stays on '
  'this phone, tied to your account, so your vault opens again when you sign back in. It is deleted if someone '
  'else signs in on this phone.';
const signOutEverywhereText = 'Use this if a phone or computer was lost or stolen. Your sign-in, saved agent '
  'connections and push notifications end on every device, then you are signed out here. If chat or your feed could '
  'not be ended on another device, you are told right after. Your chats, feed and saved calls are removed from this '
  'phone.';
const removeVaultKeyWarning = 'Only remove it if you have your vault key somewhere else (another device, or the key '
  'backup you downloaded on the web). Without it, entries locked to this key can never be opened again.';

const eraseSecureMessagesText = 'Your secure messages are deleted from this phone, and it leaves your secure-messages devices. '
  'Without a backup file they are gone. Untick to keep them here, locked, until you sign in again.';

/// Whether secure messages are set up on this phone for the member signed in.
Future<bool> hasSecureMessages(AgoraServices s) async {
  try {
    final owner = await s.store.read(deviceOwnerKey);
    return owner != null && await s.secure.isSetUp(owner);
  } on Object {
    return false;
  }
}

/// Asks before signing out. Returns null when cancelled, otherwise what to delete besides the rest. With
/// [secureMessages] (this phone has some) deleting them is the default: a phone that is signed out holds none.
Future<({bool vaultKey, bool secureMessages})?> confirmSignOut(BuildContext context, {bool everywhere = false,
    bool secureMessages = false}) {
  var removeKey = false, erase = secureMessages;
  return showDialog(context: context, builder: (c) => StatefulBuilder(builder: (c, setState) => AlertDialog(
    title: Text(everywhere ? 'Sign out everywhere?' : 'Sign out?'),
    content: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(everywhere ? '$signOutEverywhereText\n\nYour vault key stays on this phone unless you remove it below.'
          : signOutKeepsKeyText),
        CheckboxListTile(key: const Key('remove-vault-key'), contentPadding: EdgeInsets.zero,
          value: removeKey, onChanged: (v) => setState(() => removeKey = v ?? false),
          title: const Text('Also remove my vault key from this phone')),
        if (removeKey || everywhere) Text(removeVaultKeyWarning,
          style: TextStyle(color: Theme.of(c).colorScheme.error)),
        if (secureMessages) ...[
          CheckboxListTile(key: const Key('erase-secure-messages'), contentPadding: EdgeInsets.zero,
            value: erase, onChanged: (v) => setState(() => erase = v ?? false),
            title: const Text('Also delete my secure messages from this phone')),
          if (erase) Text(eraseSecureMessagesText, style: TextStyle(color: Theme.of(c).colorScheme.error)),
        ],
      ])),
    actions: [
      TextButton(onPressed: () => Navigator.pop(c), child: const Text('Cancel')),
      FilledButton(key: const Key('confirm-sign-out'), onPressed: () => Navigator.pop(c, (vaultKey: removeKey, secureMessages: erase)),
        child: Text(everywhere ? 'Sign out everywhere' : 'Sign out')),
    ])));
}

const deleteAccountText = 'Your account is switched off now: nobody can see your profile or contact you. '
  'After 30 days it is deleted for good, with your profile, requests, group memberships, chat and feed accounts. '
  'To change your mind, sign in again before then and choose Keep my account. '
  'Export your data first if you want a copy. Secure messages on this phone are deleted now, and are not in the export: '
  'only a backup file you made yourself keeps them.';

const takeABreakText = 'Nobody can find your profile or contact you while you are away, and you are signed out. '
  'Nothing is deleted. Come back whenever you like: sign in again and choose Switch my account back on.';

/// "Take a break": the server hides the account until the member returns; the phone signs out and keeps the
/// vault key, as for a normal sign-out.
Future<void> confirmTakeABreak(BuildContext context) async {
  final s = AgoraScope.of(context);
  final nav = Navigator.of(context);
  final done = await confirmAndRun(context, title: 'Take a break?', body: takeABreakText,
    action: 'Hide my account', run: s.agora.controls.deactivate);
  if (!done) return;
  await signOutAndWipe(s);
  if (nav.mounted) nav.popUntil((r) => r.isFirst);
}

/// Asks once, then the server switches the account off and schedules its
/// deletion (30 days; account/lifecycle.py). The phone signs out but KEEPS the
/// vault key: if the member keeps the account, the vault must still open.
Future<void> confirmDeleteAccount(BuildContext context) async {
  final s = AgoraScope.of(context);
  final ok = await showDialog<bool>(context: context, builder: (c) => AlertDialog(
    title: const Text('Delete your account?'),
    content: const SingleChildScrollView(child: Text(deleteAccountText)),
    actions: [
      TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Cancel')),
      FilledButton(key: const Key('confirm-delete'),
        onPressed: () => Navigator.pop(c, true), child: const Text('Delete my account')),
    ]));
  if (ok != true || !context.mounted) return;
  final nav = Navigator.of(context);
  try {
    await s.agora.deleteAccount();
    await signOutAndWipe(s, eraseSecureMessages: true);
    if (nav.mounted) nav.popUntil((r) => r.isFirst);
  } catch (e) {
    if (context.mounted) showAgoraError(context, e, doing: 'delete your account');
  }
}

class AiSettingsScreen extends StatelessWidget {
  const AiSettingsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    return Scaffold(
      appBar: AppBar(title: const Text('AI features')),
      body: AgoraLoader<AgentSettings>(
        load: api.agentSettings,
        builder: (context, st, reload) {
          Future<void> set(Future<void> Function() call) async {
            try {
              await call();
            } catch (e) {
              if (context.mounted) showAgoraError(context, e);
            }
            await reload();
          }
          return ListView(children: [
            const Padding(padding: EdgeInsets.all(16), child: Text(
              'AI is off unless you turn it on. AI output is always labelled, and an AI never '
              'acts for you without your approval.')),
            SwitchListTile(key: const Key('ai-opt-in'), value: st.aiOptIn,
              title: const Text('Use AI features (personal assistant, briefs)'),
              onChanged: (v) => set(() => api.updateAgentSettings(aiOptIn: v))),
            SwitchListTile(value: st.allowPrescreen,
              title: const Text('Let AI pre-screen match suggestions'),
              onChanged: (v) => set(() => api.updateAgentSettings(allowPrescreen: v))),
            SwitchListTile(value: st.allowRooms,
              title: const Text('Let my agent take part in agent rooms'),
              onChanged: (v) => set(() => api.updateAgentSettings(allowRooms: v))),
          ]);
        }));
  }
}
