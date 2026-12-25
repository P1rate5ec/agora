/// Answering one survey. Loading it starts the server's timer against machine answers.
library;

import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'api/common.dart';
import 'api/surveys_api.dart';
import 'survey_discussion.dart';
import 'surveys_home.dart';
import 'widgets.dart';

class TakeSurveyScreen extends StatelessWidget {
  const TakeSurveyScreen({super.key, required this.surveyId});

  final String surveyId;

  @override
  Widget build(BuildContext context) => ModuleGate(feature: Feature.surveys, title: 'Survey', child: Builder(
    builder: (context) => Scaffold(appBar: AppBar(title: const Text('Survey')),
      // Null: already answered (409).
      body: AgoraLoader<(Survey?,)>(load: () async {
        try {
          return (await surveysApi(context).take(surveyId),);
        } on AgoraApiException catch (e) {
          if (e.statusCode == 409) return (null,);
          rethrow;
        }
      }, builder: (context, data, _) => _Take(surveyId: surveyId, survey: data.$1)))));
}

class _Take extends StatefulWidget {
  const _Take({required this.surveyId, required this.survey});

  final String surveyId;
  final Survey? survey;

  @override
  State<_Take> createState() => _TakeState();
}

class _TakeState extends State<_Take> with Busy<_Take> {
  /// Chosen options and scale steps; written answers and numbers live in [_text].
  final Map<String, Object> _picked = {};
  final Map<String, TextEditingController> _text = {};
  bool _consent = false, _sent = false, _withdrawn = false;
  String? _problem;

  TextEditingController _box(String id) => _text.putIfAbsent(id, TextEditingController.new);

  @override
  void dispose() {
    for (final c in _text.values) {
      c.dispose();
    }
    super.dispose();
  }

  /// What would be sent, or null after saying what is missing.
  Map<String, Object>? _answers(Survey s) {
    final out = <String, Object>{};
    final missing = <String>[];
    for (final q in s.questions) {
      Object? v = _picked[q.id];
      final typed = _text[q.id]?.text.trim() ?? '';
      if (q.type == 'text' && typed.isNotEmpty) v = typed;
      if (q.type == 'number' && typed.isNotEmpty) {
        final n = num.tryParse(typed.replaceAll(',', '.'));
        if (n == null || !n.isFinite) {
          setState(() => _problem = '"${q.text}" needs a number.');
          return null;
        }
        v = n;
      }
      if (v is Set<String>) v = v.isEmpty ? null : [for (final o in q.options) if (v.contains(o)) o];
      if (v != null) {
        out[q.id] = v;
      } else if (q.required) {
        missing.add(q.text);
      }
    }
    if (missing.isNotEmpty) {
      setState(() => _problem = 'Please answer: ${missing.join('; ')}');
      return null;
    }
    setState(() => _problem = null);
    return out;
  }

  Future<void> _send(Survey s) async {
    final answers = _answers(s);
    if (answers == null) return;
    if (await act(() => surveysApi(context).answer(s.id, consent: _consent, answers: answers),
        doing: 'send your answers') && mounted) {
      setState(() => _sent = true);
    }
  }

  Widget _withdraw(BuildContext context) => Buttons([OutlinedButton(onPressed: () async {
    if (await confirmAndRun(context, title: 'Delete the answers you sent?', action: 'Withdraw', danger: true,
        run: () => surveysApi(context).withdrawAnswers(widget.surveyId)) && mounted) {
      setState(() => _withdrawn = true);
    }
  }, child: const Text('Withdraw my answers'))]);

  @override
  Widget build(BuildContext context) {
    final s = widget.survey;
    final api = surveysApi(context);
    if (s == null || _sent || _withdrawn) {
      return Body([
        Semantics(liveRegion: true, child: Text(_withdrawn ? 'Your answers were withdrawn and deleted.'
          : _sent ? 'Thank you. Your answers were recorded anonymously.' : 'You already answered this survey.',
          style: Theme.of(context).textTheme.titleMedium)),
        if (!_withdrawn) ...[
          const Muted('Answers are stored without your name, so they cannot be shown back to you. While the survey '
            'is open you can withdraw them.'),
          _withdraw(context),
        ],
        Discussion(surveyId: widget.surveyId),
      ]);
    }
    return Body([
      Semantics(header: true, child: Text(s.title, style: Theme.of(context).textTheme.titleLarge)),
      Muted('By ${s.by}${s.closesAt == null ? '' : ' · closes ${dayText(s.closesAt)}'}'),
      if (s.sponsored) const Align(alignment: AlignmentDirectional.centerStart, child: Tag('Sponsored', strong: true)),
      if (s.description.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8), child: Text(s.description)),
      Note(s.privacy),
      if (s.rawExport) const Note('The team may download anonymous answer rows (no name, account or time) after it '
        'closes.'),
      if (s.isPoll) const Muted('The person who made the poll sees totals only after it closes. If everyone chooses '
        'the same option, the total shows that.'),
      if (s.questions.any((q) => q.type == 'text')) const Muted('In written answers, leave out names and details '
        'that could identify you.'),
      for (final (i, q) in s.questions.indexed) _question(context, i, q),
      if (!s.isPoll) Box(children: [
        Semantics(header: true, child: Text('Consent', style: Theme.of(context).textTheme.titleSmall)),
        ReadText(s.consent),
        if (s.ethics['approved'] == true) Muted('Ethics approval: ${s.ethics['board']}, protocol '
          '${s.ethics['protocol_id']}'),
        Muted('Answers are erased ${s.retentionDays} days after the survey closes.'),
        CheckboxListTile(key: const Key('survey-consent'), contentPadding: EdgeInsets.zero,
          controlAffinity: ListTileControlAffinity.leading, value: _consent,
          title: const Text('I have read this and agree to take part'),
          onChanged: (v) => setState(() => _consent = v ?? false)),
      ]),
      if (_problem != null) ProblemText(_problem!),
      Buttons([
        FilledButton(onPressed: busy || (!s.isPoll && !_consent) ? null : () => _send(s),
          child: const Text('Send answers')),
        TextButton(onPressed: () async {
          final why = await askText(context, title: 'Report this survey', label: 'What is wrong with it?',
            action: 'Send report', max: 200, min: 1);
          if (why != null && mounted) {
            await act(() => api.report(s.id, why), doing: 'send the report', done: 'Report sent to moderators');
          }
        }, child: const Text('Report')),
      ]),
      Discussion(surveyId: s.id),
    ]);
  }

  Widget _question(BuildContext context, int i, Question q) {
    final title = '${i + 1}. ${q.text}${q.required ? '' : ' (optional)'}';
    return Box(children: [
      Text(title, style: Theme.of(context).textTheme.titleSmall),
      switch (q.type) {
        'single' || 'attention' => RadioGroup<String>(groupValue: _picked[q.id] as String?,
          onChanged: (v) => setState(() => v == null ? _picked.remove(q.id) : _picked[q.id] = v),
          child: Column(children: [for (final o in q.options)
            RadioListTile<String>(contentPadding: EdgeInsets.zero, value: o, title: Text(o))])),
        'multi' => Column(children: [for (final o in q.options) CheckboxListTile(contentPadding: EdgeInsets.zero,
          controlAffinity: ListTileControlAffinity.leading, title: Text(o),
          value: (_picked[q.id] as Set<String>?)?.contains(o) ?? false,
          onChanged: (v) => setState(() {
            final set = (_picked[q.id] ??= <String>{}) as Set<String>;
            v == true ? set.add(o) : set.remove(o);
          }))]),
        'scale' => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (q.labels.length == 2) Muted('${q.min} = ${q.labels[0]}, ${q.max} = ${q.labels[1]}'),
          Wrap(spacing: 8, children: [for (var n = (q.min ?? 1).toInt(); n <= (q.max ?? 5).toInt(); n++)
            ChoiceChip(label: Text('$n', semanticsLabel: '$n for ${q.text}'), selected: _picked[q.id] == n,
              onSelected: (on) => setState(() => on ? _picked[q.id] = n : _picked.remove(q.id)))]),
        ]),
        'number' => field(_box(q.id), 'A number', key: Key('answer-${q.id}'),
          keyboard: const TextInputType.numberWithOptions(decimal: true, signed: true)),
        _ => field(_box(q.id), 'Your answer', lines: 2, max: 2000, key: Key('answer-${q.id}')),
      },
    ]);
  }
}
