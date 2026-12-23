import 'package:cupertino_ui/cupertino_ui.dart' show CupertinoDatePicker, CupertinoDatePickerMode;
import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';

import '../api/admission.dart';
import '../app_links.dart' show PendingLinks;
import '../auth/device_wipe.dart';
import '../services.dart';
import '../widgets/agora_mark.dart';
import '../widgets/errors.dart';
import 'invite_step.dart';

/// Agora is for adults only for now (the founder, 2026-12-12; the server enforces it, AGORA_MIN_AGE).
const agoraMinimumAge = 18;

const _months = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
  'September', 'October', 'November', 'December'];

/// "18 March 1990".
String longDate(DateTime d) => '${d.day} ${_months[d.month - 1]} ${d.year}';

/// The one-time step before anything else: a place (an invite while Agora is invite-only), the Terms, and the
/// date-of-birth check. The server keeps only the outcome of the last.
class AgeStep extends StatefulWidget {
  const AgeStep({super.key, required this.onConfirmed});

  final VoidCallback onConfirmed;

  @override
  State<AgeStep> createState() => _AgeStepState();
}

class _AgeStepState extends State<AgeStep> {
  bool _busy = false;
  DateTime? _birth;

  /// Why it did not go through (a refusal, or the server could not be reached).
  String? _error;

  /// Invite, closed door and terms (invite_step.dart).
  DoorController? _door;
  PendingLinks? _links;
  String? _tried;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_door != null) return;
    _door = DoorController(AdmissionClient(AgoraScope.of(context).agora.http))
      ..addListener(() {
        if (mounted) setState(() {});
        _useOpened();
      });
    _links = AgoraScope.of(context).links..addListener(_linkOpened);
    WidgetsBinding.instance.addPostFrameCallback((_) => _door?.load());
  }

  void _linkOpened() {
    _tried = null; // opened again: try it again
    _useOpened();
  }

  /// The code of an invite link that opened the app, as soon as the door asks for one. Tried once each: "Use another
  /// code" must stay possible.
  Future<void> _useOpened() async {
    final door = _door!, links = _links!;
    await links.restored;
    if (mounted && links.cutShort && door.asksCode && !door.checking) {
      await links.forgetInvite();
      return door.useCode('cut short'); // says what a complete code looks like
    }
    final code = links.invite;
    if (!mounted || code == null || code == _tried || !door.asksCode || door.checking) return;
    _tried = code;
    await door.useCode(code);
    if (door.codeRefused) await links.forgetInvite();
  }

  @override
  void dispose() {
    _links?.removeListener(_linkOpened);
    _door?.dispose();
    super.dispose();
  }

  Future<void> _confirm() async {
    setState(() { _busy = true; _error = null; });
    try {
      final joined = await _door!.join(_birth!);
      if (joined) await _links!.forgetInvite();
      if (joined && mounted) widget.onConfirmed();
    } catch (e) {
      if (mounted) setState(() => _error = friendlyError(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _pickBirthDate() async {
    final now = DateTime.now();
    final first = DateTime(now.year - 120);
    final initial = _birth ?? DateTime(now.year - 25, now.month, now.day.clamp(1, 28));
    DateTime? picked;
    if (defaultTargetPlatform == TargetPlatform.iOS) {
      var value = initial;
      final ok = await showModalBottomSheet<bool>(context: context, showDragHandle: true,
        builder: (c) => SafeArea(child: Column(mainAxisSize: MainAxisSize.min, children: [
          SizedBox(height: 216, child: CupertinoDatePicker(mode: CupertinoDatePickerMode.date,
            initialDateTime: initial, minimumDate: first, maximumDate: now,
            onDateTimeChanged: (d) => value = d)),
          Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 16), child: SizedBox(width: double.infinity,
            child: FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Done')))),
        ])));
      if (ok == true) picked = value;
    } else {
      picked = await showDatePicker(context: context, firstDate: first, lastDate: now,
        initialDate: initial, helpText: 'Date of birth', initialDatePickerMode: DatePickerMode.year);
    }
    if (picked != null && mounted) setState(() { _birth = picked; _error = null; });
  }

  @override
  Widget build(BuildContext context) {
    final services = AgoraScope.of(context);
    final theme = Theme.of(context);
    final muted = theme.colorScheme.onSurfaceVariant;
    final door = _door!;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const Center(child: AgoraMark(size: 56)),
      const SizedBox(height: 20),
      Text('Agora is for adults $agoraMinimumAge and over.', style: theme.textTheme.titleMedium),
      const SizedBox(height: 8),
      Text('Enter your date of birth once to continue. We use it only for this check and then discard '
        'it: we keep the result, never the date.', style: theme.textTheme.bodyMedium?.copyWith(color: muted)),
      const SizedBox(height: 20),
      DoorSection(controller: door),
      if (door.asksBirthDate) Semantics(container: true, button: true, enabled: !_busy, onTap: _busy ? null : _pickBirthDate,
        label: _birth == null ? 'Date of birth, not set' : 'Date of birth, ${longDate(_birth!)}',
        child: ExcludeSemantics(child: InkWell(key: const Key('birth-date'),
          borderRadius: BorderRadius.circular(8),
          onTap: _busy ? null : _pickBirthDate,
          child: InputDecorator(
            decoration: const InputDecoration(labelText: 'Date of birth',
              prefixIcon: Icon(Icons.cake_outlined), suffixIcon: Icon(Icons.expand_more_rounded)),
            isEmpty: _birth == null,
            child: Text(_birth == null ? '' : longDate(_birth!), style: theme.textTheme.bodyLarge))))),
      if (_error != null) Padding(padding: const EdgeInsets.only(top: 12),
        child: Semantics(liveRegion: true, child: Text(_error!, key: const Key('age-error'),
          style: theme.textTheme.bodyMedium?.copyWith(color: theme.colorScheme.error)))),
      const SizedBox(height: 24),
      Align(alignment: AlignmentDirectional.centerEnd, child: Wrap(spacing: 8, runSpacing: 8, children: [
        if (services.tokens.interactive) TextButton(key: const Key('age-sign-out'),
          onPressed: _busy ? null : () => signOutAndWipe(services), child: const Text('Sign out')),
        FilledButton(key: const Key('onboarding-next'), onPressed: _busy || _birth == null || !door.canContinue ? null : _confirm,
          child: _busy ? const SizedBox.square(dimension: 18, child: CircularProgressIndicator(strokeWidth: 2))
            : const Text('Continue')),
      ])),
    ]);
  }
}
