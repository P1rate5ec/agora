import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/admission.dart';
import '../widgets/errors.dart';
import 'support.dart' show agoraWebUrl, webPage;

const _unusable = 'This invite does not work. It may have expired or been used already. '
  'Check the code, or ask for a new invite.';

/// The door part of the age step: is there a place (an invite while Agora is invite-only), and the acceptance of the
/// Terms and the Privacy policy. The age step owns the date of birth and the Continue button:
///
/// * show the date field only when [asksBirthDate];
/// * enable Continue only when [canContinue];
/// * call [join] instead of `AgoraClient.confirmAge`; when it answers false, [DoorSection] already shows why.
class DoorController extends ChangeNotifier {
  DoorController(this.api);

  final AdmissionClient api;

  DoorStatus? _status;
  Object? _loadError;
  DoorState? _closed;
  String? _code;
  String? _codeError;
  String? _notice;
  bool _agreed = false;
  bool _checking = false;
  bool _disposed = false;

  Object? get loadError => _loadError;
  bool get loading => _status == null && _loadError == null;
  bool get checking => _checking;
  bool get agreed => _agreed;
  String? get codeError => _codeError;

  /// The server said no to the code (not: it could not be asked).
  bool get codeRefused => _codeError == _unusable;

  /// Said above the terms when the server refused for them (for example a newer version).
  String? get notice => _notice;
  bool get hasInvite => _code != null;
  bool get asksTerms => _status?.asksTerms ?? false;
  bool get termsRequired => _status?.terms.required ?? false;

  /// What the person meets now.
  DoorState get state => _closed ?? ((_status?.admitted ?? false) ? DoorState.open : _status?.state ?? DoorState.open);

  bool get asksCode => _status != null && state == DoorState.inviteOnly && _code == null;
  bool get asksBirthDate => _status != null
    && (state == DoorState.open || (state == DoorState.inviteOnly && _code != null));
  bool get canContinue => asksBirthDate && (!(asksTerms && termsRequired) || _agreed);

  void _changed() {
    if (!_disposed) notifyListeners();
  }

  Future<void> load() async {
    _status = null;
    _loadError = null;
    _closed = null;
    _changed();
    try {
      _status = await api.status();
    } catch (e) {
      _loadError = e;
    }
    _changed();
  }

  void setAgreed(bool v) {
    _agreed = v;
    _changed();
  }

  void useAnotherCode() {
    _code = null;
    _codeError = null;
    _changed();
  }

  /// Checks a typed code before anything else is asked. The server's answer changes nothing there.
  Future<void> useCode(String text) async {
    final code = normaliseInviteCode(text);
    if (code == null) {
      _codeError = text.trim().isEmpty ? 'Enter your invite code.'
        : 'That does not look like a complete invite code. It has four groups of five characters after AGORA.';
      return _changed();
    }
    _checking = true;
    _codeError = null;
    _changed();
    try {
      switch (await api.checkInvite(code)) {
        case InviteCheck.ready: _code = code;
        case InviteCheck.invalid: _codeError = _unusable;
        case InviteCheck.paused: _closed = DoorState.paused;
        case InviteCheck.full: _closed = DoorState.full;
      }
    } catch (e) {
      _codeError = friendlyError(e);
    }
    _checking = false;
    _changed();
  }

  /// True: they are in. False: refused at the door, and [DoorSection] says why. Anything else (the age check, no
  /// connection) is thrown, for the age step to show as before.
  Future<bool> join(DateTime birthDate) async {
    _notice = null;
    try {
      await api.join(birthDate, inviteCode: state == DoorState.inviteOnly ? _code : null,
        termsVersion: asksTerms && _agreed ? _status!.terms.version : null);
      return true;
    } catch (e) {
      switch (doorRefusal(e)) {
        case null: rethrow;
        case DoorRefusal.paused: _closed = DoorState.paused;
        case DoorRefusal.full: _closed = DoorState.full;
        case DoorRefusal.inviteInvalid || DoorRefusal.inviteRequired:
          final invalid = doorRefusal(e) == DoorRefusal.inviteInvalid;
          if (state != DoorState.inviteOnly) await load(); // the door changed since this step was opened
          _code = null;
          _codeError = invalid ? _unusable : 'Enter your invite code.';
        case DoorRefusal.termsRequired || DoorRefusal.termsChanged:
          _agreed = false;
          await load();
          _notice = friendlyError(e);
      }
      _changed();
      return false;
    }
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}

/// Shows what [DoorController] needs from the person: nothing when Agora is open and no terms are asked.
class DoorSection extends StatefulWidget {
  const DoorSection({super.key, required this.controller, this.webBase = agoraWebUrl});

  final DoorController controller;
  final String webBase;

  @override
  State<DoorSection> createState() => _DoorSectionState();
}

class _DoorSectionState extends State<DoorSection> {
  final _text = TextEditingController();

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  Widget _link(String label, String path) {
    final url = webPage(path, base: widget.webBase);
    return url == null ? const SizedBox.shrink() : TextButton.icon(
      icon: const Icon(Icons.open_in_new_rounded, size: 16), label: Text(label),
      onPressed: () => launchUrl(url, mode: LaunchMode.externalApplication));
  }

  Widget _message(BuildContext context, String title, String text, {List<Widget> actions = const []}) {
    final theme = Theme.of(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Semantics(header: true, liveRegion: true, child: Text(title, style: theme.textTheme.titleMedium)),
      const SizedBox(height: 8),
      Text(text, style: theme.textTheme.bodyMedium?.copyWith(color: theme.colorScheme.onSurfaceVariant)),
      if (actions.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 12),
        child: Wrap(spacing: 8, runSpacing: 4, children: actions)),
    ]);
  }

  Widget _codeForm(BuildContext context, DoorController c) => Column(
    crossAxisAlignment: CrossAxisAlignment.start, children: [
      _message(context, 'Agora is invite-only for now.', 'You are signed in, but you need an invite to join.'),
      const SizedBox(height: 16),
      TextField(key: const Key('invite-code'), controller: _text, enabled: !c.checking,
        autocorrect: false, enableSuggestions: false, textCapitalization: TextCapitalization.characters,
        textInputAction: TextInputAction.done, onSubmitted: (_) => c.useCode(_text.text),
        decoration: InputDecoration(labelText: 'Invite code', errorText: c.codeError, errorMaxLines: 4,
          helperText: 'From your invite e-mail. You can paste the whole link.', helperMaxLines: 3)),
      const SizedBox(height: 12),
      Wrap(spacing: 8, runSpacing: 4, children: [
        FilledButton(key: const Key('use-invite'), onPressed: c.checking ? null : () => c.useCode(_text.text),
          child: Text(c.checking ? 'Checking your invite' : 'Use this invite')),
        _link('Join the waitlist', '/'),
      ]),
    ]);

  Widget _terms(BuildContext context, DoorController c) {
    final theme = Theme.of(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      if (c.notice != null) Padding(padding: const EdgeInsets.only(bottom: 4),
        child: Semantics(liveRegion: true, child: Text(c.notice!, key: const Key('terms-notice'),
          style: theme.textTheme.bodyMedium?.copyWith(color: theme.colorScheme.error)))),
      CheckboxListTile(key: const Key('accept-terms'), contentPadding: EdgeInsets.zero,
        controlAffinity: ListTileControlAffinity.leading, value: c.agreed, onChanged: (v) => c.setAgreed(v ?? false),
        title: const Text('I have read and accept the Terms and the Privacy policy.')),
      Wrap(spacing: 8, children: [_link('Terms', '/terms'), _link('Privacy policy', '/privacy')]),
    ]);
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(listenable: widget.controller, builder: (context, _) {
    final c = widget.controller;
    if (c.loadError case final Object e) return AgoraErrorState(error: e, onRetry: c.load);
    if (c.loading) {
      return const Center(child: Padding(padding: EdgeInsets.all(24),
        child: CircularProgressIndicator(semanticsLabel: 'Loading')));
    }
    final retry = OutlinedButton(key: const Key('door-retry'), onPressed: c.load, child: const Text('Try again'));
    return switch (c.state) {
      DoorState.paused => _message(context, 'Agora is not taking new members right now.',
        'An invite you already have is not used up. Please try again later.', actions: [retry]),
      DoorState.full => _message(context, 'Agora is full right now.',
        'Every place is taken. An invite you already have is not used up. Please try again later.', actions: [retry]),
      _ when c.asksCode => _codeForm(context, c),
      _ => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (c.state == DoorState.inviteOnly) Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          const Text('Your invite is ready.', key: Key('invite-ready')),
          TextButton(onPressed: c.useAnotherCode, child: const Text('Use another code')),
        ]),
        if (c.asksTerms) _terms(context, c),
      ]),
    };
  });
}
