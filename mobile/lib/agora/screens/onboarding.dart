import 'package:cupertino_ui/cupertino_ui.dart' show CupertinoDatePicker, CupertinoDatePickerMode;
import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../auth/device_wipe.dart';
import '../services.dart';
import '../widgets/agora_mark.dart';
import '../widgets/errors.dart';
import 'profile.dart' show splitList;

/// Agora is for adults only for now (the founder, 2026-12-12; the server enforces it, AGORA_MIN_AGE).
const agoraMinimumAge = 18;

const _months = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
  'September', 'October', 'November', 'December'];

/// "18 March 1990".
String longDate(DateTime d) => '${d.day} ${_months[d.month - 1]} ${d.year}';

const goalOptions = ['collaborator', 'co-author', 'mentor', 'mentee', 'study group'];
const careerStages = ['undergrad', 'masters', 'phd', 'postdoc', 'faculty', 'industry', 'independent', 'other'];
// TODO(reconcile): pull goal/career-stage options from GET /v1/profile/taxonomy.

/// Multi-step onboarding: a one-time date-of-birth check (18+), then the profile steps defined in
/// profile/service.py (basics, research, goals, open questions; links optional).
class OnboardingFlow extends StatefulWidget {
  const OnboardingFlow({super.key, required this.onDone, this.needsAdultConfirm = true, this.onAgeConfirmed});

  final VoidCallback onDone;
  final bool needsAdultConfirm;

  /// Called once the age check passes; when null the profile steps follow directly.
  final VoidCallback? onAgeConfirmed;

  @override
  State<OnboardingFlow> createState() => _OnboardingFlowState();
}

class _OnboardingFlowState extends State<OnboardingFlow> {
  late int _index = widget.needsAdultConfirm ? 0 : 1;
  bool _busy = false;
  DateTime? _birth;
  /// Why the age step did not go through (a refusal, or the server could not be reached).
  String? _ageError;

  final _name = TextEditingController();
  final _bio = TextEditingController();
  final _fields = TextEditingController();
  final _methods = TextEditingController();
  final _topics = TextEditingController();
  final _questions = TextEditingController();
  final _availability = TextEditingController();
  String? _stage;
  final Set<String> _goals = {};

  static const _titles = ['Confirm your age', 'About you', 'Your research', 'What you are looking for', 'Open questions'];
  static const _stepNames = [null, 'basics', 'research', 'goals', 'open'];

  @override
  void dispose() {
    for (final c in [_name, _bio, _fields, _methods, _topics, _questions, _availability]) {
      c.dispose();
    }
    super.dispose();
  }

  ProfileUpdate _dataFor(String step) => switch (step) {
    'basics' => ProfileUpdate(displayName: _name.text.trim(), bio: _bio.text.trim()),
    'research' => ProfileUpdate(fields: splitList(_fields.text),
      methods: splitList(_methods.text), topics: splitList(_topics.text)),
    'goals' => ProfileUpdate(careerStage: _stage, goals: _goals.toList()),
    _ => ProfileUpdate(
      openQuestions: [for (final l in _questions.text.split('\n')) if (l.trim().isNotEmpty) l.trim()],
      availability: _availability.text.trim()),
  };

  Future<void> _next({bool skip = false}) async {
    final api = AgoraScope.of(context).agora;
    setState(() { _busy = true; _ageError = null; });
    try {
      if (_index == 0) {
        await api.confirmAge(_birth!);
        final then = widget.onAgeConfirmed;
        if (then != null) {
          then();
          return;
        }
      } else {
        final step = _stepNames[_index]!;
        await api.saveOnboardingStep(step, skip ? const ProfileUpdate() : _dataFor(step), skip: skip);
      }
      if (_index == _titles.length - 1) {
        widget.onDone();
      } else if (mounted) {
        setState(() => _index++);
      }
    } catch (e) {
      if (!mounted) return;
      if (_index == 0) {
        setState(() => _ageError = friendlyError(e));
      } else {
        showAgoraError(context, e, doing: 'save');
      }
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
    if (picked != null && mounted) setState(() { _birth = picked; _ageError = null; });
  }

  Widget _agePage(BuildContext context) {
    final theme = Theme.of(context);
    final muted = theme.colorScheme.onSurfaceVariant;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const Center(child: AgoraMark(size: 56)),
      const SizedBox(height: 20),
      Text('Agora is for adults $agoraMinimumAge and over.', style: theme.textTheme.titleMedium),
      const SizedBox(height: 8),
      Text('Enter your date of birth once to continue. We use it only for this check and then discard '
        'it: we keep the result, never the date.', style: theme.textTheme.bodyMedium?.copyWith(color: muted)),
      const SizedBox(height: 20),
      Semantics(button: true, label: _birth == null ? 'Date of birth, not set' : 'Date of birth, ${longDate(_birth!)}',
        child: ExcludeSemantics(child: InkWell(key: const Key('birth-date'),
          borderRadius: BorderRadius.circular(8),
          onTap: _busy ? null : _pickBirthDate,
          child: InputDecorator(
            decoration: const InputDecoration(labelText: 'Date of birth',
              prefixIcon: Icon(Icons.cake_outlined), suffixIcon: Icon(Icons.expand_more_rounded)),
            isEmpty: _birth == null,
            child: Text(_birth == null ? '' : longDate(_birth!), style: theme.textTheme.bodyLarge))))),
      if (_ageError != null) Padding(padding: const EdgeInsets.only(top: 12),
        child: Text(_ageError!, key: const Key('age-error'),
          style: theme.textTheme.bodyMedium?.copyWith(color: theme.colorScheme.error))),
    ]);
  }

  Widget _page(BuildContext context) => switch (_index) {
    0 => _agePage(context),
    1 => Column(children: [
      TextField(controller: _name, decoration: const InputDecoration(labelText: 'Display name')),
      TextField(controller: _bio, maxLines: 4, decoration: const InputDecoration(labelText: 'Short bio')),
    ]),
    2 => Column(children: [
      TextField(controller: _fields, decoration: const InputDecoration(labelText: 'Fields (comma separated)')),
      TextField(controller: _methods, decoration: const InputDecoration(labelText: 'Methods')),
      TextField(controller: _topics, decoration: const InputDecoration(labelText: 'Topics')),
    ]),
    3 => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      DropdownButton<String>(value: _stage, hint: const Text('Career stage'), isExpanded: true,
        items: [for (final s in careerStages) DropdownMenuItem(value: s, child: Text(s))],
        onChanged: (v) => setState(() => _stage = v)),
      const SizedBox(height: 8),
      Wrap(spacing: 6, children: [for (final g in goalOptions) FilterChip(
        label: Text(g), selected: _goals.contains(g),
        onSelected: (on) => setState(() => on ? _goals.add(g) : _goals.remove(g)))]),
    ]),
    _ => Column(children: [
      TextField(controller: _questions, maxLines: 4,
        decoration: const InputDecoration(labelText: 'Open questions (one per line)')),
      TextField(controller: _availability, decoration: const InputDecoration(labelText: 'Availability')),
    ]),
  };

  @override
  Widget build(BuildContext context) {
    final canContinue = !_busy && (_index != 0 || _birth != null);
    final profileSteps = _titles.length - 1;
    final services = AgoraScope.of(context);
    return Scaffold(
      appBar: AppBar(title: Text(_titles[_index]), automaticallyImplyLeading: false),
      body: SafeArea(child: ListView(padding: const EdgeInsets.all(16), children: [
        if (_index > 0) ...[
          LinearProgressIndicator(value: _index / profileSteps),
          const SizedBox(height: 16),
        ],
        _page(context),
        const SizedBox(height: 24),
        Row(mainAxisAlignment: MainAxisAlignment.end, children: [
          if (_index > 0) TextButton(onPressed: _busy ? null : () => _next(skip: true),
            child: const Text('Skip for now')),
          if (_index == 0 && services.tokens.interactive) TextButton(key: const Key('age-sign-out'),
            onPressed: _busy ? null : () => signOutAndWipe(services), child: const Text('Sign out')),
          const SizedBox(width: 8),
          FilledButton(key: const Key('onboarding-next'),
            onPressed: canContinue ? _next : null,
            child: _busy ? const SizedBox.square(dimension: 18, child: CircularProgressIndicator(strokeWidth: 2))
              : Text(_index == _titles.length - 1 ? 'Finish' : 'Continue')),
        ]),
      ])));
  }
}
