import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../api/mvp_models.dart' show visibilityLevels;
import '../career_stages.dart';
import '../features/feature_forms.dart';
import '../services.dart';
import '../timezones.dart';
import '../widgets/errors.dart';
import '../widgets/parts.dart';
import 'privacy.dart' show fieldLabel, visibilityWords;

/// What a member can be looking for (the same as on the web).
const goalOptions = ['collaborator', 'co-author', 'mentor', 'mentee', 'study group'];

String capital(String s) => s.isEmpty ? s : s[0].toUpperCase() + s.substring(1);

List<String> splitList(String text) =>
  [for (final s in text.split(',')) if (s.trim().isNotEmpty) s.trim()];

/// The member's whole profile, with "who sees this" under each part. Sends only what changed; leaving with changes
/// asks first.
class EditProfileScreen extends StatefulWidget {
  const EditProfileScreen({super.key, required this.profile});

  final AgoraProfile profile;

  @override
  State<EditProfileScreen> createState() => _EditProfileScreenState();
}

class _EditProfileScreenState extends State<EditProfileScreen> {
  static String _questionLines(AgoraProfile p) => p.openQuestions.join('\n');

  late final _was = <String, String>{
    'display_name': widget.profile.displayName, 'bio': widget.profile.bio,
    'fields': widget.profile.fields.join(', '), 'methods': widget.profile.methods.join(', '),
    'topics': widget.profile.topics.join(', '), 'languages': widget.profile.languages.join(', '),
    'open_questions': _questionLines(widget.profile), 'availability': widget.profile.availability ?? '',
  };
  late final _text = {for (final e in _was.entries) e.key: TextEditingController(text: e.value)};
  late String? _stage = widget.profile.careerStage == null ? null : canonicalStage(widget.profile.careerStage!);
  late String? _zone = widget.profile.timezone;
  late final _goals = {...widget.profile.goals};
  late final _levels = <String, String>{...widget.profile.visibility};
  bool _saving = false;
  String? _problem;

  @override
  void dispose() {
    for (final c in _text.values) {
      c.dispose();
    }
    super.dispose();
  }

  String? _changed(String key) => _text[key]!.text.trim() == _was[key]!.trim() ? null : _text[key]!.text.trim();
  List<String>? _changedList(String key) => _changed(key) == null ? null : splitList(_text[key]!.text);

  Map<String, String> get _changedLevels => {
    for (final e in _levels.entries) if (widget.profile.visibility[e.key] != e.value) e.key: e.value};

  ProfileUpdate get _changes {
    final goals = widget.profile.goals;
    final stage = widget.profile.careerStage == null ? null : canonicalStage(widget.profile.careerStage!);
    return ProfileUpdate(displayName: _changed('display_name'), bio: _changed('bio'), fields: _changedList('fields'),
      methods: _changedList('methods'), topics: _changedList('topics'), languages: _changedList('languages'),
      careerStage: _stage == stage ? null : _stage, timezone: _zone == widget.profile.timezone ? null : _zone,
      goals: _goals.length == goals.length && _goals.containsAll(goals) ? null : _goals.toList(),
      openQuestions: _changed('open_questions') == null ? null
        : [for (final l in _text['open_questions']!.text.split('\n')) if (l.trim().isNotEmpty) l.trim()],
      availability: _changed('availability'), visibility: _changedLevels.isEmpty ? null : _changedLevels);
  }

  bool get _dirty => _changes.toJson().isNotEmpty;

  Future<void> _save() async {
    if (_text['display_name']!.text.trim().isEmpty) {
      setState(() => _problem = 'Your profile needs a name.');
      return;
    }
    if (!_dirty) return Navigator.pop(context, false);
    setState(() { _saving = true; _problem = null; });
    try {
      await AgoraScope.of(context).agora.updateProfile(_changes);
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) setState(() { _saving = false; _problem = friendlyError(e); });
    }
  }

  Future<void> _leave() async {
    if (_saving) return;
    if (_dirty && !await confirmAndRun(context, title: 'Discard your changes?',
        body: 'What you changed here has not been saved.', action: 'Discard', cancel: 'Keep editing', danger: true,
        run: () async {})) {
      return;
    }
    if (mounted) Navigator.pop(context);
  }

  Widget _who(String field) {
    final level = visibilityLevels.contains(_levels[field]) ? _levels[field]! : 'private';
    return Choice<String>(key: Key('who-$field'), label: 'Who sees your ${fieldLabel(field).toLowerCase()}', value: level,
      options: {for (final l in visibilityLevels) l: visibilityWords[l]!}, onChanged: (v) => setState(() => _levels[field] = v));
  }

  Widget _box(String key, String label, int max, {int lines = 1, String? helper}) => Field(key: Key('edit-$key'),
    label: label, controller: _text[key]!, maxLength: max, lines: lines, helper: helper);

  Widget _part(String title, List<Widget> children) => Card(margin: const EdgeInsets.only(bottom: 12), child: Padding(
    padding: const EdgeInsets.all(12), child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Semantics(header: true, child: Text(title, style: Theme.of(context).textTheme.titleMedium)), ...children])));

  @override
  Widget build(BuildContext context) {
    final zones = [for (final (name, _, _) in timezones) name];
    return PopScope(canPop: false, onPopInvokedWithResult: (popped, _) { if (!popped) unawaited(_leave()); },
      child: Scaffold(
        appBar: AppBar(title: const Text('Edit profile'), actions: [
          TextButton(key: const Key('save-profile'), onPressed: _saving ? null : _save,
            child: Text(_saving ? 'Saving…' : 'Save'))]),
        body: SafeArea(child: ListView(padding: const EdgeInsets.all(12), children: [
          if (_problem case final problem?) Padding(padding: const EdgeInsets.only(bottom: 12), child: ProblemText(problem)),
          _part('Basics', [
            _box('display_name', 'Display name', 200),
            _box('bio', 'Bio', 3000, lines: 3, helper: 'What you work on, in a sentence or two'), _who('bio'),
          ]),
          _part('Research', [
            const HelpText('Separate several with commas.', padding: EdgeInsets.only(top: 4)),
            _box('fields', 'Fields', 2000), _who('fields'),
            _box('methods', 'Methods', 2000), _who('methods'),
            _box('topics', 'Topics', 2000), _who('topics'),
            Choice<String?>(key: const Key('edit-stage'), label: 'Career stage', value: _stage,
              options: {if (_stage == null) null: 'Not set', ...careerStages,
                if (_stage != null && !careerStages.containsKey(_stage)) _stage: careerStageLabel(_stage!)},
              onChanged: (v) => setState(() => _stage = v)),
            _who('career_stage'),
          ]),
          _part('Looking for', [
            Wrap(spacing: 6, children: [for (final g in {...goalOptions, ...widget.profile.goals}) FilterChip(
              label: Text(capital(g)), selected: _goals.contains(g),
              onSelected: (on) => setState(() => on ? _goals.add(g) : _goals.remove(g)))]),
            _who('goals'),
          ]),
          _part('Open questions', [
            _box('open_questions', 'What are you stuck on?', 5000, lines: 3, helper: 'One per line, up to 10'),
            _who('open_questions'),
          ]),
          _part('Languages and time', [
            _box('languages', 'Languages (comma separated)', 400), _who('languages'),
            Choice<String?>(key: const Key('edit-zone'), label: 'Time zone', value: _zone, options: {
              if (_zone == null) null: 'Not set', if (_zone != null && !zones.contains(_zone)) _zone: _zone!,
              for (final z in zones) z: z.replaceAll('_', ' ')}, onChanged: (v) => setState(() => _zone = v)),
            _who('timezone'),
            _box('availability', 'Availability', 500, lines: 2, helper: 'For example: Tuesday afternoons'),
            _who('availability'),
          ]),
        ]))));
  }
}
