import 'dart:convert';
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';
import 'package:share_plus/share_plus.dart';

import '../api/agora_models.dart';
import '../api/mvp_models.dart';
import '../auth/device_wipe.dart';
import '../services.dart';
import '../widgets/loader.dart';
import 'about.dart';
import 'policy.dart';
import 'safety.dart';
import 'support.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/errors.dart';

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
        ListTile(leading: const AgoraGlyph('private'), title: const Text('Profile visibility'),
          subtitle: const Text('Who sees each field'), onTap: () => _go(context, const VisibilityScreen())),
        ListTile(leading: const AgoraGlyph('know'), title: const Text('AI features'),
          subtitle: const Text('Opt in or out'), onTap: () => _go(context, const AiSettingsScreen())),
        ListTile(leading: const AgoraGlyph('bell'), title: const Text('Notifications'),
          onTap: () => _go(context, const NotificationPrefsScreen())),
        ListTile(key: const Key('safety'), leading: const AgoraGlyph('block'), title: const Text('Safety'),
          subtitle: const Text('Blocked people, muted words, your reports and appeals'),
          onTap: () => _go(context, const SafetyScreen())),
        ListTile(key: const Key('sessions'), leading: const AgoraGlyph('key'),
          title: const Text('Where you are signed in'),
          subtitle: const Text('See your sessions and end any you do not recognise'),
          onTap: () => _go(context, const SessionsScreen())),
        const Divider(),
        ListTile(key: const Key('export-data'), leading: const AgoraGlyph('record'),
          title: const Text('Export my data'),
          subtitle: const Text('A copy of everything Agora holds about you, as a file'),
          onTap: () => exportMyData(context, s)),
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
          subtitle: const Text('Ends every session on every device, then signs out here'),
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
    final data = await s.agora.exportMyData();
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
/// [everywhere], the server ends every session first; if that fails nothing changes here.
Future<void> _signOut(BuildContext context, {bool everywhere = false}) async {
  final s = AgoraScope.of(context);
  final nav = Navigator.of(context);
  final removeKey = await confirmSignOut(context, everywhere: everywhere);
  if (removeKey == null || !context.mounted) return;
  try {
    await signOutAndWipe(s, everywhere: everywhere, removeVaultKey: removeKey);
  } catch (e) {
    if (context.mounted) showAgoraError(context, e, doing: 'sign out everywhere');
    return;
  }
  if (nav.mounted) nav.popUntil((r) => r.isFirst);
}

const signOutKeepsKeyText = 'Your chats, feed and saved calls are removed from this phone. Your vault key stays on '
  'this phone, tied to your account, so your vault opens again when you sign back in. It is deleted if someone '
  'else signs in on this phone.';
const signOutEverywhereText = 'Every session on every device ends (use this if a phone or computer was lost or '
  'stolen), then you are signed out here. Your chats, feed and saved calls are removed from this phone.';
const removeVaultKeyWarning = 'Only remove it if you have your vault key somewhere else (another device, or the key '
  'backup you downloaded on the web). Without it, entries locked to this key can never be opened again.';

/// Asks before signing out. Returns null when cancelled, otherwise whether to remove the vault key too.
Future<bool?> confirmSignOut(BuildContext context, {bool everywhere = false}) {
  var removeKey = false;
  return showDialog<bool>(context: context, builder: (c) => StatefulBuilder(builder: (c, setState) => AlertDialog(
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
      ])),
    actions: [
      TextButton(onPressed: () => Navigator.pop(c), child: const Text('Cancel')),
      FilledButton(key: const Key('confirm-sign-out'), onPressed: () => Navigator.pop(c, removeKey),
        child: Text(everywhere ? 'Sign out everywhere' : 'Sign out')),
    ])));
}

const deleteAccountText = 'Your account is switched off now: nobody can see your profile or contact you. '
  'After 30 days it is deleted for good, with your profile, requests, group memberships, chat and feed accounts. '
  'To change your mind, sign in again before then and choose Keep my account. '
  'Export your data first if you want a copy.';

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
    await signOutAndWipe(s);
    if (nav.mounted) nav.popUntil((r) => r.isFirst);
  } catch (e) {
    if (context.mounted) showAgoraError(context, e, doing: 'delete your account');
  }
}

String fieldLabel(String f) => f.replaceAll('_', ' ').replaceFirstMapped(
  RegExp('^.'), (m) => m[0]!.toUpperCase());

class VisibilityScreen extends StatelessWidget {
  const VisibilityScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    return Scaffold(
      appBar: AppBar(title: const Text('Profile visibility')),
      body: AgoraLoader<AgoraProfile>(
        load: api.myProfile,
        builder: (context, p, reload) => ListView(children: [
          const Padding(padding: EdgeInsets.all(16), child: Text(
            'Public: anyone. Followers: people who follow you. Matches: people you are connected with. '
            'Private: only you.')),
          for (final f in profileContentFields) ListTile(
            title: Text(fieldLabel(f)),
            trailing: DropdownButton<String>(
              key: Key('vis-$f'),
              value: visibilityLevels.contains(p.visibility[f]) ? p.visibility[f] : 'private',
              items: [for (final l in visibilityLevels) DropdownMenuItem(value: l, child: Text(l))],
              onChanged: (l) async {
                if (l == null) return;
                try {
                  await api.setVisibility({f: l});
                } catch (e) {
                  if (context.mounted) showAgoraError(context, e);
                }
                await reload();
              })),
        ])));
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

/// Kinds shown on the phone; the server also accepts finer kinds and `*`.
const _prefKinds = {
  '*': 'Everything (default)',
  'chat': 'Chat messages',
  'request': 'Requests and interviews',
  'feed': 'Feed (likes, replies, follows)',
  'group': 'Groups',
};

class NotificationPrefsScreen extends StatelessWidget {
  const NotificationPrefsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    return Scaffold(
      appBar: AppBar(title: const Text('Notifications')),
      body: AgoraLoader<NotificationPrefs>(
        load: api.notificationPrefs,
        builder: (context, prefs, reload) {
          Future<void> save(Future<void> Function() call) async {
            try {
              await call();
            } catch (e) {
              if (context.mounted) showAgoraError(context, e);
            }
            await reload();
          }
          return ListView(children: [
            // Honest about this phone: without a push registration only the in-app list works.
            if (AgoraScope.of(context).push.registeredToken == null) const Padding(
              key: Key('push-not-set-up'), padding: EdgeInsets.fromLTRB(16, 16, 16, 0),
              child: Text('Push notifications are not set up on this phone yet. '
                'Your alerts still appear in the Alerts tab.')),
            for (final e in _prefKinds.entries) ...[
              ListTile(title: Text(e.value)),
              SwitchListTile(key: Key('push-${e.key}'), dense: true, title: const Text('Push'),
                value: prefs.kind(e.key).push,
                onChanged: (v) => save(() => api.updateNotificationPrefs(
                  kinds: {e.key: prefs.kind(e.key).copyWith(push: v)}))),
              SwitchListTile(dense: true, title: const Text('In the app'),
                value: prefs.kind(e.key).inApp,
                onChanged: (v) => save(() => api.updateNotificationPrefs(
                  kinds: {e.key: prefs.kind(e.key).copyWith(inApp: v)}))),
            ],
            const Divider(),
            SwitchListTile(value: prefs.pushIncludeBody,
              title: const Text('Show previews in push notifications'),
              subtitle: const Text('Names and message text. Off: only "New message on Agora" goes through Apple/Google'),
              onChanged: (v) => save(() => api.updateNotificationPrefs(pushIncludeBody: v))),
            ListTile(title: const Text('Quiet hours'),
              subtitle: Text(prefs.quietStart == null ? 'Off'
                : '${prefs.quietStart} to ${prefs.quietEnd}'),
              trailing: prefs.quietStart == null
                ? TextButton(child: const Text('22:00 to 07:00'), onPressed: () => save(() =>
                    api.updateNotificationPrefs(quietStart: '22:00', quietEnd: '07:00')))
                : TextButton(child: const Text('Turn off'), onPressed: () => save(() =>
                    api.updateNotificationPrefs(clearQuiet: true)))),
          ]);
        }));
  }
}
