import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'cold_read_api.dart';
import 'feature_forms.dart';
import 'feature_parts.dart';

/// The member's own abstracts, and handing in a new one.
class MyAbstractsTab extends StatefulWidget {
  const MyAbstractsTab({super.key});

  @override
  State<MyAbstractsTab> createState() => _MyAbstractsTabState();
}

class _MyAbstractsTabState extends State<MyAbstractsTab> {
  int _version = 0;

  Future<void> _submit() async {
    final made = await openScreen<Object?>(context, const SubmitAbstractScreen());
    if (made is! Submission || !mounted) return;
    showAgoraSnack(context, 'Handed in. We tell you when a reading arrives.');
    await openScreen<void>(context, SubmissionScreen(submissionId: made.id));
    if (mounted) setState(() => _version++);
  }

  @override
  Widget build(BuildContext context) => PagedList<SubmissionRow>(key: ValueKey(_version),
    load: AgoraScope.of(context).features.coldRead.submissions, idOf: (s) => s.id,
    header: [Padding(padding: const EdgeInsets.all(12),
      child: FilledButton(onPressed: _submit, child: const Text('Get a cold read')))],
    empty: const EmptyNote(title: 'No abstracts yet',
      text: 'Hand in an abstract, and people who do not know you say what they understood after one minute.'),
    item: (context, s, reload) => Panel(title: s.title.isEmpty ? 'Untitled' : s.title, onTap: () async {
      await openScreen<void>(context, SubmissionScreen(submissionId: s.id));
      if (context.mounted) await reload();
    }, children: [
      Quiet([s.readings == 0 ? 'No readings yet' : countOf(s.readings, 'reading', 'readings'),
        s.open ? 'looking for readers' : 'closed', if (s.createdAt != null) agoWords(s.createdAt)].join(' · ')),
    ]));
}

class SubmitAbstractScreen extends StatefulWidget {
  const SubmitAbstractScreen({super.key});

  static const shortest = 200, longest = 4000;

  @override
  State<SubmitAbstractScreen> createState() => _SubmitAbstractScreenState();
}

class _SubmitAbstractScreenState extends State<SubmitAbstractScreen> {
  final _title = TextEditingController(), _abstract = TextEditingController(), _field = TextEditingController();
  String _target = 'outside_field';
  int? _readers;
  bool _asked = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_asked) return;
    _asked = true;
    unawaited(AgoraScope.of(context).features.coldRead.me().then(
      (m) { if (mounted) setState(() => _readers = m.readersNext); }, onError: (_) {}));
  }

  @override
  void dispose() {
    for (final c in [_title, _abstract, _field]) {
      c.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final n = _abstract.text.trim().length;
    return FormPage(title: 'Get a cold read',
      action: _readers == null ? 'Ask for readers' : 'Ask ${countOf(_readers!, 'reader', 'readers')}',
      check: () => _title.text.trim().isEmpty ? 'Give it a title.'
        : n < SubmitAbstractScreen.shortest ? 'The abstract needs ${SubmitAbstractScreen.shortest - n} more characters.'
        : _target == 'field' && _field.text.trim().isEmpty ? 'Name the field.' : null,
      dirty: () => n > 0,
      run: () => AgoraScope.of(context).features.coldRead.submit(title: _title.text.trim(),
        abstract: _abstract.text.trim(), target: _target, field: _target == 'field' ? _field.text.trim() : ''),
      children: [
        const Text('People you know, work with or have written with are never asked. Readers do not learn who you are, '
          'but they do read your text, so take out names if that matters.'),
        Field(label: 'Title', controller: _title, maxLength: 300),
        Field(label: 'Abstract', controller: _abstract, maxLength: SubmitAbstractScreen.longest, lines: 8,
          onChanged: (_) => setState(() {}), helper: n >= SubmitAbstractScreen.shortest ? null
            : '${SubmitAbstractScreen.shortest - n} more characters needed'),
        const SectionTitle('Who should read it?'),
        RadioGroup<String>(groupValue: _target, onChanged: (v) => setState(() => _target = v ?? _target),
          child: const Column(children: [
            RadioListTile<String>(value: 'outside_field', contentPadding: EdgeInsets.zero,
              title: Text('Someone outside my field')),
            RadioListTile<String>(value: 'anyone', contentPadding: EdgeInsets.zero, title: Text('Anyone')),
            RadioListTile<String>(value: 'field', contentPadding: EdgeInsets.zero, title: Text('Someone from one field')),
          ])),
        if (_target == 'field') Field(label: 'Which field?', controller: _field, maxLength: 200, hint: 'Ecology'),
        if (_readers != null) Quiet('Some people open it and never answer, so up to ${_readers! + 2} people may see your '
          'text. You can always see how many did.'),
      ]);
  }
}

/// One abstract beside what its readers understood.
class SubmissionScreen extends StatelessWidget {
  const SubmissionScreen({super.key, required this.submissionId});

  final String submissionId;

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).features.coldRead;
    return Scaffold(appBar: AppBar(title: const Text('Cold read')), body: AgoraLoader<(Submission, ColdReadMe)>(
      load: () async => (await api.submission(submissionId), await api.me()),
      missing: 'This abstract is not here. It may have been deleted.',
      builder: (context, data, reload) {
        final (s, me) = data;
        final people = s.readings.where((r) => !r.ai).length;
        Future<void> go(Future<void> Function() run, [String? done]) async {
          if (await act(context, run, done: done)) await reload();
        }
        return ListView(physics: const AlwaysScrollableScrollPhysics(), padding: const EdgeInsets.symmetric(vertical: 8), children: [
          Panel(title: s.title.isEmpty ? 'Untitled' : s.title, children: [
            Quiet(!s.open ? 'Closed: no more readers are asked.' : [
              '$people of ${s.wanted} readings are in.', s.pending > 0
                ? '${s.pending == 1 ? '1 reader has' : '${s.pending} readers have'} been asked.'
                : 'We are looking for readers.',
              if (s.openUntil != null) 'Open until ${dayText(s.openUntil)}.'].join(' ')),
            ReadText(s.abstract),
            if (s.missedByAll.isNotEmpty) ...[
              const Text('No reader mentioned these words of yours:'),
              Tags([for (final t in s.missedByAll) Tag(t)]),
            ],
            Quiet('${s.openedBy == 0 ? 'Nobody has opened it yet.' : s.openedBy == 1 ? '1 person has opened it.'
              : '${s.openedBy} people have opened it.'} Never more than ${s.maxOpens} can.'),
            if (s.sealed) const Quiet('The exact text and date were sealed when you handed it in, so you can show you '
              'had it that day.'),
          ]),
          const SectionTitle('What readers understood'),
          if (s.readings.isEmpty) const EmptyNote(title: 'No readings yet',
            text: 'We tell you as soon as one arrives. It can take a day or two.'),
          for (final r in s.readings) _ReadingPanel(reading: r, reload: reload),
          if (s.readings.isNotEmpty) Panel(title: 'In short', children: [
            if (s.comparison.isNotEmpty) s.comparisonByAi
              ? AiWords(s.comparison, note: 'Written by AI from the readings. It may be wrong.')
              : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [Words(s.comparison),
                  const Quiet('A simple check of which words came back. No AI was used.')]),
            Buttons([BusyButton(s.comparison.isEmpty ? 'Compare with my abstract' : 'Compare again',
              busyLabel: 'Working…', onPressed: () => go(() => api.compare(s.id)))]),
          ]),
          if (me.aiReady && s.readings.length - people < 2) Panel(title: 'An AI reader', children: me.aiOptedIn ? [
            const Quiet('An AI reads your abstract too and answers the same questions. It is not a person and is always '
              'marked as AI. Your text is sent to the AI only if you press the button.'),
            Buttons([BusyButton('Ask an AI reader', busyLabel: 'Reading…', onPressed: () => go(() => api.askAiReader(s.id)))]),
          ] : const [Quiet('AI features are off for you. Turn them on in Settings to add an AI reader.')]),
          Padding(padding: const EdgeInsets.symmetric(horizontal: 12), child: Wrap(spacing: 8, children: [
            if (s.open) OutlinedButton(child: const Text('Stop asking'), onPressed: () async {
              if (await confirmAndRun(context, title: 'Ask no more readers?', body: 'You keep the readings you have.',
                  action: 'Stop asking', run: () => api.close(s.id))) {
                await reload();
              }
            }),
            TextButton(child: const Text('Delete'), onPressed: () async {
              final gone = await confirmAndRun(context, title: 'Delete the abstract and all its readings for good?',
                action: 'Delete', danger: true, run: () => api.remove(s.id));
              if (gone && context.mounted) Navigator.pop(context);
            }),
          ])),
        ]);
      }));
  }
}

class _ReadingPanel extends StatelessWidget {
  const _ReadingPanel({required this.reading, required this.reload});

  final Reading reading;
  final Future<void> Function() reload;

  @override
  Widget build(BuildContext context) {
    final r = reading;
    final api = AgoraScope.of(context).features.coldRead;
    Future<void> helped() async {
      if (!r.canThank) {
        if (await act(context, () => api.helpful(r.id, true), done: 'The reader hears that it helped.')) await reload();
        return;
      }
      if (await writeText(context, title: 'Say thanks', label: 'A few words of thanks (optional)', maxLength: 1000,
          action: 'Send thanks', intro: 'This reader agreed to be thanked by name. They see your name, and may show your '
            'thanks on their profile.', run: (note) => api.helpful(r.id, true, note: note)) && context.mounted) {
        showAgoraSnack(context, 'Thanks sent.');
        await reload();
      }
    }
    return Panel(title: r.ai ? 'AI reader' : r.label, children: [
      if (r.ai) const Tags([Tag('AI, not a person', strong: true)]),
      Facts([for (final q in coldReadQuestions.entries) (q.value, r.understood[q.key])]),
      if (r.missed.isNotEmpty) Quiet('Did not mention: ${r.missed.join(', ')}'),
      if (!r.ai && r.helpful != null) Quiet(r.helpful! ? 'You said this helped.' : 'You said this did not help.'),
      if (!r.ai) Buttons([
        if (r.helpful == null) ...[
          BusyButton('This helped', onPressed: helped),
          BusyButton('Not really', look: ButtonLook.text, onPressed: () async {
            if (await act(context, () => api.helpful(r.id, false), done: 'Noted. The reader is not told.')) await reload();
          }),
        ],
        TextButton(child: const Text('Report'), onPressed: () async {
          if (await reportWith(context, title: 'Report ${r.label}', maxDetails: 400,
              send: (reason, details) => api.reportReading(r.id, reason, details))) {
            await reload();
          }
        }),
      ]),
    ]);
  }
}
