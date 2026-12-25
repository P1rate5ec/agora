/// My group polls: writing a draft, publishing it (free), closing it and reading the totals. An Agora-wide survey
/// made on the website can be read here; it is paid, so changing it stays on the website.
library;

import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart' show AgoraGroup;
import '../features/launch_features.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'api/common.dart';
import 'api/surveys_api.dart';
import 'survey_discussion.dart';
import 'survey_results.dart';
import 'surveys_home.dart';
import 'widgets.dart';

class ManageSurveyScreen extends StatelessWidget {
  const ManageSurveyScreen({super.key, required this.surveyId});

  final String surveyId;

  @override
  Widget build(BuildContext context) => ModuleGate(feature: Feature.surveys, title: 'My poll', child: Builder(
    builder: (context) => Scaffold(appBar: AppBar(title: const Text('My poll')),
      body: AgoraLoader<(Survey, Results?, String?)>(load: () async {
        final api = surveysApi(context);
        final s = await api.owned(surveyId);
        if (s.status == 'draft') return (s, null, null);
        try {
          return (s, await api.results(surveyId), null);
        } on AgoraApiException catch (e) {
          if (e.statusCode != 403) rethrow;
          return (s, null, friendlyError(e));
        }
      }, builder: (context, data, reload) => _Manage(survey: data.$1, results: data.$2, problem: data.$3,
        reload: reload)))));
}

class _Manage extends StatefulWidget {
  const _Manage({required this.survey, required this.results, required this.problem, required this.reload});

  final Survey survey;
  final Results? results;
  final String? problem;
  final Future<void> Function() reload;

  @override
  State<_Manage> createState() => _ManageState();
}

class _ManageState extends State<_Manage> with Busy<_Manage> {
  Future<void> _ask(String title, String action, Future<void> Function() run, {String? body, bool danger = false}) async {
    if (await confirmAndRun(context, title: title, body: body, action: action, danger: danger, run: run)) {
      await widget.reload();
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = widget.survey;
    final api = surveysApi(context);
    final poll = s.isPoll, draft = s.status == 'draft', live = s.status == 'live';
    return Body([
      Semantics(header: true, child: Text(s.title.isEmpty ? 'Untitled draft' : s.title,
        style: Theme.of(context).textTheme.titleLarge)),
      Muted('${poll ? 'Group poll' : 'Agora-wide survey'} · ${surveyStatus[s.status] ?? s.status}'
        '${s.closesAt == null ? '' : ' · ${live ? 'closes' : 'closed'} ${dayText(s.closesAt)}'}'),
      if (!poll) const Note(surveysOnTheWeb),
      if (s.description.isNotEmpty) Text(s.description),
      for (final (i, q) in s.questions.indexed) Muted('${i + 1}. ${q.text} '
        '(${questionTypes[q.type] ?? q.type}${q.options.isEmpty ? '' : ': ${q.options.join(', ')}'})'),
      Buttons([
        if (poll && draft) FilledButton(onPressed: () => _ask('Publish this poll?', 'Publish',
          () => api.publishPoll(s.id), body: 'Your group is told, and the questions can no longer be changed.'),
          child: const Text('Publish')),
        if (poll && draft) OutlinedButton(onPressed: () async {
          await push(context, PollEditorScreen(draft: s));
          await widget.reload();
        }, child: const Text('Edit')),
        if (poll && (live || s.status == 'paused')) OutlinedButton(onPressed: () => _ask('Close this now?', 'Close',
          () => api.close(s.id), body: 'Nobody can answer after that.'), child: const Text('Close')),
        if (poll && live) OutlinedButton(onPressed: () => _ask('Keep it open 7 more days?', 'Extend',
          () => api.extend(s.id, 7)), child: const Text('Extend 7 days')),
        // A paid survey is managed where it was paid for.
        if (poll) TextButton(onPressed: () async {
          if (await confirmAndRun(context, title: 'Delete it and every answer?', action: 'Delete', danger: true,
              run: () => api.remove(s.id)) && context.mounted) {
            Navigator.pop(context);
          }
        }, child: const Text('Delete')),
      ]),
      if (!draft) ...[
        const Heading('Results'),
        if (widget.problem != null) Note(widget.problem!),
        if (widget.results != null) ResultsBody(results: widget.results!),
        Discussion(surveyId: s.id),
      ],
    ]);
  }
}

class PollEditorScreen extends StatelessWidget {
  const PollEditorScreen({super.key, this.draft});

  final Survey? draft;

  @override
  Widget build(BuildContext context) {
    final title = draft == null ? 'New group poll' : 'Edit draft';
    return ModuleGate(feature: Feature.surveys, title: title, child: Builder(builder: (context) => Scaffold(
      appBar: AppBar(title: Text(title)),
      body: AgoraLoader<List<AgoraGroup>>(load: AgoraScope.of(context).agora.myGroups,
        builder: (context, groups, _) => groups.isEmpty
          ? emptyList('A poll belongs to a group. Join or start a group first.')
          : _Editor(groups: groups, draft: draft)))));
  }
}

class _Draft {
  _Draft([Question? q]) : type = q?.type ?? 'single', required = q?.required ?? true,
    text = TextEditingController(text: q?.text ?? ''),
    options = TextEditingController(text: q?.options.join('\n') ?? ''), min = q?.min?.toInt() ?? 1,
    max = q?.max?.toInt() ?? 5, expected = q?.expected, labels = q?.labels ?? const [];
  String type;
  bool required;
  String? expected;
  int min, max;
  final List<String> labels;
  final TextEditingController text, options;

  bool get hasOptions => const {'single', 'multi', 'attention'}.contains(type);
  List<String> get lines => [for (final l in options.text.split('\n')) if (l.trim().isNotEmpty) l.trim()];

  Json toJson() => {'type': type, 'text': text.text.trim(), 'required': type == 'attention' || required,
    if (hasOptions) 'options': lines,
    if (type == 'attention') 'expected': ?expected,
    if (type == 'scale') ...{'min': min, 'max': max, if (labels.isNotEmpty) 'labels': labels}};

  void dispose() {
    text.dispose();
    options.dispose();
  }
}

class _Editor extends StatefulWidget {
  const _Editor({required this.groups, required this.draft});

  final List<AgoraGroup> groups;
  final Survey? draft;

  @override
  State<_Editor> createState() => _EditorState();
}

class _EditorState extends State<_Editor> with Busy<_Editor> {
  late String _group = widget.draft?.groupId ?? widget.groups.first.id;
  late final _title = TextEditingController(text: widget.draft?.title ?? '');
  late final _description = TextEditingController(text: widget.draft?.description ?? '');
  late final List<_Draft> _questions = [for (final q in widget.draft?.questions ?? const <Question>[]) _Draft(q),
    if (widget.draft?.questions.isEmpty ?? true) _Draft()];
  final List<_Draft> _removed = [];

  @override
  void dispose() {
    _title.dispose();
    _description.dispose();
    for (final q in [..._questions, ..._removed]) {
      q.dispose();
    }
    super.dispose();
  }

  bool get _ready => _title.text.trim().length >= 3 && _questions.every((q) => q.text.text.trim().isNotEmpty
    && (!q.hasOptions || q.lines.length >= 2) && (q.type != 'attention' || q.lines.contains(q.expected)));

  Future<void> _save() async {
    final api = surveysApi(context);
    final questions = [for (final q in _questions) q.toJson()];
    final title = _title.text.trim(), about = _description.text.trim();
    String? id = widget.draft?.id;
    final ok = await act(() async => id == null
      ? id = (await api.createPoll(groupId: _group, title: title, description: about, questions: questions)).id
      : await api.updatePoll(id!, title: title, description: about, questions: questions), doing: 'save the poll');
    if (!ok || !mounted) return;
    if (widget.draft != null) {
      Navigator.pop(context);
    } else {
      await Navigator.of(context).pushReplacement(
        MaterialPageRoute<void>(builder: (_) => ManageSurveyScreen(surveyId: id!)));
    }
  }

  @override
  Widget build(BuildContext context) {
    void redraw([String? _]) => setState(() {});
    return Body([
      const Muted('Free. Members of the group answer anonymously.'),
      const Muted(surveysOnTheWeb),
      if (widget.draft == null) Choice<String>(label: 'Group', value: _group,
        options: {for (final g in widget.groups) g.id: g.name}, onChanged: (v) => _group = v ?? _group),
      field(_title, 'Title', max: 200, key: const Key('poll-title'), onChanged: redraw),
      field(_description, 'Description (optional)', lines: 2, max: 5000),
      for (final (i, q) in _questions.indexed) Box(key: ObjectKey(q), children: [
        Text('Question ${i + 1}', style: Theme.of(context).textTheme.titleSmall),
        Choice<String>(label: 'Type', value: q.type, options: questionTypes,
          onChanged: (v) => setState(() => q.type = v ?? q.type)),
        field(q.text, 'Question', lines: 1, max: 500, key: Key('question-$i'), onChanged: redraw),
        if (q.hasOptions) const Muted('2 to 12 options.'),
        if (q.hasOptions) field(q.options, 'One option per line', lines: 3, key: Key('options-$i'),
          onChanged: redraw),
        if (q.type == 'attention') Choice<String>(label: 'Correct answer',
          value: q.lines.contains(q.expected) ? q.expected : null, options: {for (final l in q.lines) l: l},
          onChanged: (v) => setState(() => q.expected = v)),
        if (q.type == 'scale') ...[
          Choice<int>(label: 'Lowest', value: q.min, options: {for (var n = 0; n < 10; n++) n: '$n'},
            onChanged: (v) => setState(() => q.min = v ?? q.min)),
          Choice<int>(label: 'Highest', value: q.max, options: {for (var n = 1; n <= 10; n++) n: '$n'},
            onChanged: (v) => setState(() => q.max = v ?? q.max)),
        ],
        if (q.type != 'attention') CheckboxListTile(contentPadding: EdgeInsets.zero,
          controlAffinity: ListTileControlAffinity.leading, title: const Text('Required'), value: q.required,
          onChanged: (v) => setState(() => q.required = v ?? true)),
        if (_questions.length > 1) Buttons([TextButton(
          onPressed: () => setState(() => _removed.add(_questions.removeAt(i))),
          child: Text('Remove question ${i + 1}'))]),
      ]),
      Buttons([
        OutlinedButton(onPressed: _questions.length >= 40 ? null : () => setState(() => _questions.add(_Draft())),
          child: const Text('Add a question')),
        FilledButton(onPressed: busy || !_ready ? null : _save, child: const Text('Save draft')),
      ]),
    ]);
  }
}
