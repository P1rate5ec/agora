import 'package:material_ui/material_ui.dart';

import '../api/account_controls.dart';
import '../auth/oidc_browser.dart' show SignInCancelled;
import '../auth/reauth.dart';
import '../services.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'safety.dart' show SessionsScreen;

/// Security (Settings): how the member signs in, two-step sign-in, recovery codes, recent sign-ins and a short
/// checkup. Every set-up step happens on the sign-in server's own page in the system browser
/// (auth/token_provider.dart `runSetUp`): this app never asks for or shows a password, code or key.
class SecurityScreen extends StatefulWidget {
  const SecurityScreen({super.key});

  @override
  State<SecurityScreen> createState() => _SecurityScreenState();
}

class _SecurityScreenState extends State<SecurityScreen> {
  String? _busy;
  String? _note;
  String? _problem;

  Future<void> _setUp(String method, Future<void> Function() reload) async {
    if (_busy != null) return;
    final s = AgoraScope.of(context);
    final nav = Navigator.of(context);
    final messenger = ScaffoldMessenger.maybeOf(context);
    setState(() { _busy = method; _note = null; _problem = null; });
    try {
      final action = await s.agora.controls.setUpAction(method);
      if (!s.tokens.canRunSetUp) {
        _finish(problem: 'Sign-in settings cannot be changed from this version of the app.');
        return;
      }
      final done = await s.tokens.runSetUp(action);
      // The sign-in page can switch members: the other one is signed out and this screen is left.
      if (!await sameMemberOrLeave(s, nav, messenger)) return;
      _finish(note: done ? 'Done. Your sign-in settings are updated.' : 'Nothing was changed.');
      if (mounted) await reload();
    } on SignInCancelled {
      _finish(note: 'Nothing was changed.');
    } catch (e) {
      _finish(problem: "Couldn't open sign-in settings. ${friendlyError(e)}");
    }
  }

  void _finish({String? note, String? problem}) {
    if (mounted) setState(() { _busy = null; _note = note; _problem = problem; });
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Security')),
    // The outcome stays in view whichever row was tapped.
    body: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (_note != null || _problem != null) Material(color: Theme.of(context).colorScheme.surfaceContainerHighest,
        child: Padding(padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12), child: _problem != null
          ? ProblemText(_problem!)
          : Semantics(liveRegion: true, child: Text(_note!, key: const Key('security-note'))))),
      Expanded(child: AgoraLoader<SecurityOverview>(
      load: AgoraScope.of(context).agora.controls.security,
      builder: (context, o, reload) => ListView(padding: const EdgeInsets.only(bottom: 32), children: [
        const HelpText('Keep your account yours: add a second step at sign-in, save recovery codes and check where '
          'you are signed in. Setting these up opens the Agora sign-in page in your browser and brings you back.',
          padding: EdgeInsets.fromLTRB(16, 16, 16, 0)),
        const SectionTitle('How you sign in'),
        ..._methods(o, reload),
        const _WhatAreCodes(),
        if (o.checkup.isNotEmpty) ...[const SectionTitle('Security checkup'), ..._checkup(o)],
        const HelpText('We tell you when someone signs in from a new device or your sign-in settings change.'),
        const Divider(),
        ListTile(key: const Key('security-sessions'), leading: const AgoraGlyph('key'),
          title: const Text('Where you are signed in'),
          subtitle: const Text('See your sessions and end any you do not recognise'),
          trailing: const Icon(Icons.chevron_right),
          onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const SessionsScreen()))),
        const RecentSignIns(),
      ]))),
    ]));

  List<Widget> _methods(SecurityOverview o, Future<void> Function() reload) {
    final left = o.recoveryCodesLeft;
    final codes = !o.recoveryCodes ? 'Not set up'
      : left == null ? 'Saved' : left <= 3 ? 'Only $left left: make a new set' : '$left codes left';
    // Recovery codes back up the authenticator app, so that comes first.
    final codesReady = o.twoFactor || o.recoveryCodes;
    Widget row(String method, String title, String status, String? label, String spoken, {bool enabled = true}) =>
      ActionRow(key: Key('method-$method'), title: Text(title), subtitle: Text(status),
        actions: [if (label != null) OutlinedButton(key: Key('setup-$method'),
          onPressed: _busy != null || !enabled ? null : () => _setUp(method, reload),
          child: Text(_busy == method ? 'Opening…' : label, semanticsLabel: _busy == method ? 'Opening' : spoken))]);
    return [
      row('password', 'Password', o.password
          ? (o.passwordSetAt == null ? 'Set' : 'Set ${agoWords(o.passwordSetAt)}')
          : 'You sign in with another account',
        o.password ? 'Change' : 'Set', o.password ? 'Change password' : 'Set a password'),
      row('totp', 'Authenticator app', o.authenticatorApp
          ? "On: you'll enter a code from the app when you sign in" : 'Off',
        o.authenticatorApp ? null : 'Set up', 'Set up authenticator app'),
      row('passkey', 'Passkeys', o.passkeys > 0
          ? '${o.passkeys} saved: sign in with your fingerprint, face or device PIN' : 'None yet',
        o.passkeys > 0 ? 'Add' : 'Set up', o.passkeys > 0 ? 'Add another passkey' : 'Set up a passkey'),
      row('recovery-codes', 'Recovery codes',
        codesReady ? codes : 'Turn on the authenticator app first; recovery codes back it up.',
        o.recoveryCodes ? 'New set' : 'Set up', o.recoveryCodes ? 'Make a new set of recovery codes'
          : 'Set up recovery codes', enabled: codesReady),
    ];
  }

  List<Widget> _checkup(SecurityOverview o) => o.checkup.every((c) => c.done)
    ? const [ListTile(leading: Icon(Icons.check_circle_rounded),
        title: Text('All done. Your account is well protected.'))]
    : [for (final c in o.checkup) MergeSemantics(child: ListTile(dense: true,
        leading: Icon(c.done ? Icons.check_circle_rounded : Icons.radio_button_unchecked_rounded,
          semanticLabel: c.done ? 'Done' : 'To do'),
        title: Text(c.title)))];
}

class _WhatAreCodes extends StatelessWidget {
  const _WhatAreCodes();

  @override
  Widget build(BuildContext context) => const ExpansionTile(key: Key('what-are-codes'),
    title: Text('What are recovery codes?'), childrenPadding: EdgeInsets.fromLTRB(16, 0, 16, 16),
    children: [Text('Recovery codes let you sign in if you lose your phone or authenticator app. You get about 10 '
      'one-time codes. Save them somewhere safe, like a password manager or a printed page. Each code works once. '
      'When only a few are left, make a new set: the old codes stop working.')]);
}

/// Where the account signed in from lately. Loads on its own, so a failure never hides the sign-in methods.
class RecentSignIns extends StatefulWidget {
  const RecentSignIns({super.key});

  @override
  State<RecentSignIns> createState() => _RecentSignInsState();
}

class _RecentSignInsState extends State<RecentSignIns> {
  Future<List<KnownDevice>>? _future;

  void _load() => _future = AgoraScope.of(context).agora.controls.knownDevices();

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_future == null) _load();
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<List<KnownDevice>>(future: _future, builder: (context, snap) {
    final items = snap.data;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const SectionTitle('Recent sign-ins'),
      if (snap.connectionState != ConnectionState.done)
        const Padding(padding: EdgeInsets.all(16), child: LinearProgressIndicator(semanticsLabel: 'Loading'))
      else if (snap.hasError)
        PartProblem(text: 'Could not load your recent sign-ins.', error: snap.error!, onRetry: () => setState(_load))
      else if (items!.isEmpty)
        const HelpText('No sign-ins recorded in the last 180 days.')
      else for (final d in items) ListTile(leading: const Icon(Icons.devices_rounded),
        title: Text(d.device.isEmpty ? 'A device' : d.device),
        subtitle: Text('Last seen ${agoWords(d.lastSeen)} · first seen ${agoWords(d.firstSeen)}')),
      const HelpText('We keep only the kind of browser and device, for 180 days, to warn you about a sign-in from '
        'somewhere new.'),
    ]);
  });
}
