import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../api/json_http.dart';
import '../career_stages.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/match_answers.dart';
import '../widgets/parts.dart';
import 'age_step.dart';
import 'papers.dart' show PapersImport;
import 'privacy.dart' show VisibilityScreen;
import 'profile_edit.dart' show capital, goalOptions, splitList;
import 'profile_preview.dart';
import 'recognition.dart';

export 'age_step.dart' show agoraMinimumAge, longDate;

/// Multi-step onboarding: a one-time date-of-birth check (18+, age_step.dart), then the profile steps defined in
/// profile/service.py (basics, research, goals, open questions), with the optional matching questions among them and
/// the co-author switch on the last page when the server offers those.
///
/// The steps start from what the server has saved and send only what the member changed, so a box they never
/// touched can not empty a saved answer. Nothing in them is compulsory: Finish and "I'll finish this later" both
/// tell the server and let the member in, and the last step says what is still empty.
class OnboardingFlow extends StatefulWidget {
  const OnboardingFlow({super.key, required this.onDone, this.needsAdultConfirm = true, this.onAgeConfirmed});

  /// The member finished the steps or put them off, and the server knows.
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

  /// What the server has; null until it was read. Nothing is shown or saved before that.
  AgoraProfile? _profile;
  Object? _loadError;
  bool _resumed = false;

  /// Text of each box, and what it was when it was last read or saved.
  final Map<String, TextEditingController> _text = {
    for (final k in ['display_name', 'bio', 'fields', 'methods', 'topics', 'open_questions', 'availability'])
      k: TextEditingController()};
  final Map<String, String> _kept = {};
  String? _stage, _keptStage;
  Set<String> _goals = {}, _keptGoals = {};

  static const _titles = ['Confirm your age', 'About you', 'Your research', 'What you are looking for',
    'Open questions', 'Better matches (optional)', 'Your papers (optional)', 'Who sees what (optional)'];
  static const _stepNames = ['', 'basics', 'research', 'goals', 'open'];

  /// The matching questions, when the server offers them: not one of its profile steps, so passing them by saves
  /// nothing and nothing is asked again.
  static const _matchPage = 5;

  /// Papers and privacy: each saves for itself, like the matching questions.
  static const _papersPage = 6, _privacyPage = 7;
  MatchDraft? _match;

  /// The pages after the age check, in order.
  List<int> get _pages => [1, 2, _papersPage, 3, if (_match != null) _matchPage, _privacyPage, 4];
  int get _at => _pages.indexOf(_index);
  bool get _last => _index == _pages.last;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_index > 0 && _profile == null && _loadError == null) _load();
  }

  @override
  void dispose() {
    _match?.dispose();
    for (final c in _text.values) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _offerMatch() async {
    try {
      final a = await AgoraScope.of(context).agora.matching.answers();
      if (mounted && a.enabled && a.levels.isNotEmpty && _match == null) setState(() => _match = MatchDraft(a));
    } catch (_) {
      // Optional: they are on Discover too.
    }
  }

  Future<void> _load() async {
    unawaited(_offerMatch());
    try {
      final p = await AgoraScope.of(context).agora.myProfile();
      if (!mounted) return;
      _keep('display_name', p.displayName);
      _keep('bio', p.bio);
      _keep('fields', p.fields.join(', '));
      _keep('methods', p.methods.join(', '));
      _keep('topics', p.topics.join(', '));
      _keep('open_questions', p.openQuestions.join('\n'));
      _keep('availability', p.availability ?? '');
      setState(() {
        _stage = _keptStage = (p.careerStage?.isEmpty ?? true) ? null : canonicalStage(p.careerStage!);
        _goals = {...p.goals};
        _keptGoals = {...p.goals};
        _profile = p;
        // Pick up at the first step that is neither done nor skipped.
        final at = _stepNames.indexOf(p.onboarding?.nextStep ?? '');
        if (at > 1) {
          _index = at;
          _resumed = true;
        }
      });
    } catch (e) {
      if (mounted) setState(() => _loadError = e);
    }
  }

  void _keep(String key, String text) {
    _kept[key] = text.trim();
    _text[key]!.text = text;
  }

  String _now(String key) => _text[key]!.text.trim();

  /// The box's text when the member changed it, else null (not sent).
  String? _changed(String key) => _now(key) == _kept[key] ? null : _now(key);

  List<String>? _changedList(String key) => _changed(key) == null ? null : splitList(_now(key));

  ProfileUpdate _changesIn(int step) => switch (step) {
    // A name is never taken away: an emptied box keeps the saved one (and gets it back below).
    1 => ProfileUpdate(displayName: _now('display_name').isEmpty ? null : _changed('display_name'),
      bio: _changed('bio')),
    2 => ProfileUpdate(fields: _changedList('fields'), methods: _changedList('methods'),
      topics: _changedList('topics')),
    3 => ProfileUpdate(careerStage: _stage == _keptStage ? null : _stage,
      goals: _goals.length == _keptGoals.length && _goals.containsAll(_keptGoals) ? null : _goals.toList()),
    _ => ProfileUpdate(
      openQuestions: _changed('open_questions') == null ? null
        : [for (final l in _now('open_questions').split('\n')) if (l.trim().isNotEmpty) l.trim()],
      availability: _changed('availability')),
  };

  static const _boxes = [<String>[], ['display_name', 'bio'], ['fields', 'methods', 'topics'], <String>[],
    ['open_questions', 'availability']];

  Future<void> _saveStep({bool skip = false}) async {
    final step = _index;
    if (step == _matchPage) {
      if (!skip && _match!.dirty) await _match!.save(AgoraScope.of(context).agora.matching);
      return;
    }
    if (step == _papersPage || step == _privacyPage) return;
    // As sent: what is typed while the call runs is not saved yet.
    final sent = {for (final k in _boxes[step]) k: _now(k)};
    final stage = _stage, goals = {..._goals};
    await AgoraScope.of(context).agora.saveOnboardingStep(_stepNames[step], _changesIn(step), skip: skip);
    if (!mounted) return;
    if (sent['display_name']?.isEmpty ?? false) {
      sent.remove('display_name');
      if (_now('display_name').isEmpty) _text['display_name']!.text = _kept['display_name']!;
    }
    _kept.addAll(sent);
    if (step == 3) {
      _keptStage = stage;
      _keptGoals = goals;
    }
  }

  /// Runs [action] with the buttons off, and says why when it fails; the member stays where they are.
  Future<void> _run(Future<void> Function() action) async {
    setState(() => _busy = true);
    try {
      await action();
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: 'save');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _next({bool skip = false}) => _run(() async {
    final api = AgoraScope.of(context).agora;
    await _saveStep(skip: skip);
    if (!mounted) return;
    if (!_last) return _show(_pages[_at + 1]);
    await _tell(api.finishOnboarding);
  });

  Future<void> _back() => _run(() async {
    await _saveStep();
    if (mounted) _show(_pages[_at - 1]);
  });

  Future<void> _later() => _run(() async {
    final api = AgoraScope.of(context).agora;
    if (_profile != null) await _saveStep();
    await _tell(api.finishOnboardingLater);
  });

  Future<void> _tell(Future<OnboardingState> Function() call) async {
    try {
      await call();
    } on AgoraApiException catch (e) {
      // A server from before these two routes: the answers are saved, and that must not keep anyone out.
      if (e.statusCode != 404 && e.statusCode != 405) rethrow;
    }
    if (mounted) widget.onDone();
  }

  void _show(int index) => setState(() { _index = index; _resumed = false; });

  /// What a full profile still lacks (profile/service.py STEPS), as the boxes stand now.
  List<String> get _missing => [
    if (_now('display_name').isEmpty) 'display name',
    if (_now('bio').isEmpty) 'short bio',
    if (splitList(_now('fields')).isEmpty) 'fields',
    if (_stage == null) 'career stage',
    if (_goals.isEmpty) 'what you are looking for',
    if (_now('open_questions').isEmpty) 'open questions',
  ];

  Widget _box(String key, String label, {int lines = 1, int? max}) => Padding(padding: const EdgeInsets.only(bottom: 12),
    child: TextField(key: Key('ob-$key'), controller: _text[key], maxLines: lines, minLines: 1, maxLength: max,
      onChanged: _last ? (_) => setState(() {}) : null, // the list of what is empty follows
      decoration: InputDecoration(labelText: label, counterText: '')));

  Widget _page(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: switch (_index) {
    1 => [
      const HelpText('A name and one field or topic are enough to get suggestions. Everything else can wait.',
        padding: EdgeInsets.only(bottom: 12)),
      _box('display_name', 'Display name', max: 200),
      _box('bio', 'Short bio', lines: 6, max: 3000),
    ],
    2 => [
      _box('fields', 'Fields (comma separated)'),
      _box('methods', 'Methods (comma separated)'),
      _box('topics', 'Topics (comma separated)'),
    ],
    3 => [
      DropdownButton<String>(key: const Key('ob-stage'), value: _stage, hint: const Text('Career stage'),
        isExpanded: true, items: [
          for (final e in careerStages.entries) DropdownMenuItem(value: e.key, child: Text(e.value)),
          // A saved stage this app does not know stays selectable.
          if (_stage != null && !careerStages.containsKey(_stage))
            DropdownMenuItem(value: _stage, child: Text(careerStageLabel(_stage!))),
        ],
        onChanged: (v) => setState(() => _stage = v)),
      const SizedBox(height: 8),
      Wrap(spacing: 6, children: [for (final g in {...goalOptions, ..._profile!.goals}) FilterChip(
        label: Text(capital(g)), selected: _goals.contains(g),
        onSelected: (on) => setState(() => on ? _goals.add(g) : _goals.remove(g)))]),
    ],
    _papersPage => const [
      HelpText('Your papers say best what you work on. You can also do this later under Settings.',
        padding: EdgeInsets.only(bottom: 12)),
      PapersImport(),
    ],
    _privacyPage => [
      const HelpText('Your name is visible to members. Most other parts start with your connections only. Look at it as '
        'somebody else, and change what you like.', padding: EdgeInsets.only(bottom: 12)),
      ListTile(contentPadding: EdgeInsets.zero, key: const Key('ob-visibility'), title: const Text('Who sees each field'),
        trailing: const Icon(Icons.chevron_right), onTap: () => Navigator.of(context).push(
          MaterialPageRoute<void>(builder: (_) => const VisibilityScreen()))),
      ListTile(contentPadding: EdgeInsets.zero, key: const Key('ob-preview'), title: const Text('What others see'),
        trailing: const Icon(Icons.chevron_right), onTap: () => Navigator.of(context).push(
          MaterialPageRoute<void>(builder: (_) => const ProfilePreviewScreen()))),
    ],
    _matchPage => [MatchAnswersFields(draft: _match!, busy: _busy)],
    _ => [
      _box('open_questions', 'Open questions (one per line)', lines: 6),
      _box('availability', 'Availability', lines: 3, max: 500),
      if (_missing.isNotEmpty) Semantics(liveRegion: true, child: Text(
        'Still empty: ${_missing.join(', ')}. You can finish now and add them any time from Profile.',
        key: const Key('ob-missing'))),
    ],
  });

  Widget _steps(BuildContext context) {
    Widget inset(List<Widget> children) => Padding(padding: const EdgeInsets.symmetric(horizontal: 16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children));
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      inset([
        LinearProgressIndicator(value: (_at + 1) / _pages.length, semanticsLabel: 'Part ${_at + 1} of ${_pages.length}'),
        const SizedBox(height: 16),
        if (_resumed) const Padding(padding: EdgeInsets.only(bottom: 12), child: Text(
          'Welcome back. Your answers were saved; you are picking up where you left off.')),
        AbsorbPointer(absorbing: _busy, child: _page(context)),
      ]),
      if (_last) const OverlapSection(optional: true),
      if (_last) const RecognitionSection(optional: true),
      inset([
        const SizedBox(height: 24),
        Wrap(alignment: WrapAlignment.end, spacing: 8, runSpacing: 8, children: [
          if (_at > 0) TextButton(key: const Key('onboarding-back'), onPressed: _busy ? null : _back,
            child: const Text('Back')),
          if (!_last) TextButton(onPressed: _busy ? null : () => _next(skip: true), child: const Text('Skip for now')),
          FilledButton(key: const Key('onboarding-next'), onPressed: _busy ? null : _next,
            child: _busy ? const SizedBox.square(dimension: 18, child: CircularProgressIndicator(strokeWidth: 2))
              : Text(_last ? 'Finish' : 'Continue')),
        ]),
        _laterButton(),
      ]),
    ]);
  }

  Widget _laterButton() => Align(alignment: AlignmentDirectional.centerEnd, child: TextButton(
    key: const Key('onboarding-later'), onPressed: _busy ? null : _later, child: const Text("I'll finish this later")));

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(_titles[_index]), automaticallyImplyLeading: false),
    body: SafeArea(child: _index > 0 && _profile == null
      ? _loadError == null ? const Center(child: CircularProgressIndicator(semanticsLabel: 'Loading your profile'))
        : Column(children: [
            Expanded(child: AgoraErrorState(error: _loadError!, title: "Couldn't load your profile", onRetry: () {
              setState(() => _loadError = null);
              _load();
            })),
            Padding(padding: const EdgeInsets.all(16), child: _laterButton()),
          ])
      : ListView(key: ValueKey(_index), padding: const EdgeInsets.symmetric(vertical: 16), children: [
          if (_index == 0) Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: AgeStep(onConfirmed: () {
            final then = widget.onAgeConfirmed;
            if (then != null) return then();
            _show(1);
            _load();
          })) else _steps(context),
        ])));
}
