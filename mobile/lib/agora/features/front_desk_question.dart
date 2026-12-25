import 'package:material_ui/material_ui.dart';

import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'feature_forms.dart';
import 'feature_parts.dart';
import 'front_desk_api.dart';
import 'launch_features.dart';
import 'second_opinion.dart' show askSecondOpinion;

/// Why a question waits for a person, in the author's words.
const _why = {'no_notes': 'None of the notes readers may see cover this yet.',
  'low_confidence': 'The AI was not sure enough to answer.',
  'needs_approval': 'The AI wrote an answer. Nothing is sent until you approve it.',
  'desk_budget': "The AI has reached this desk's limit for today.", 'ai_failed': 'The AI could not answer.'};
const _by = {'desk': 'The AI answered this by itself', 'approved': 'Written by AI, approved by you or a helper',
  'assisted': 'Written with AI help, approved by you or a helper',
  'author': 'Answered by you or a helper'};

/// The public page is kept for up to a minute, so a change is not there at once.
const onPageSoon = 'It appears on the public page within about a minute.';

/// An answer with who wrote it; AI is always named.
class DeskAnswer extends StatelessWidget {
  const DeskAnswer({super.key, required this.text, required this.by, required this.label});

  final String text, by, label;

  @override
  Widget build(BuildContext context) => const {'desk', 'approved', 'assisted'}.contains(by) ? AiWords(text, note: label)
    : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [Words(text), Quiet(label)]);
}

/// One question on its own screen (opened from a notification), whatever its state.
class DeskQuestionScreen extends StatelessWidget {
  const DeskQuestionScreen({super.key, required this.deskId, required this.questionId});

  final String deskId;
  final String questionId;

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).features.frontDesk;
    return Scaffold(appBar: AppBar(title: const Text("A reader's question")), body: AgoraLoader<(Desk, DeskQuestion)>(
      load: () async => (await api.desk(deskId), await api.question(deskId, questionId)),
      missing: 'This question is not here any more. The reader may have taken it back.',
      builder: (context, data, reload) => ListView(physics: const AlwaysScrollableScrollPhysics(), children: [
        Padding(padding: const EdgeInsets.fromLTRB(16, 12, 16, 0), child: Quiet('About ${data.$1.title}')),
        DeskQuestionPanel(desk: data.$1, question: data.$2, onChanged: reload),
      ])));
  }
}

/// One question with everything its author can do about it.
class DeskQuestionPanel extends StatefulWidget {
  const DeskQuestionPanel({super.key, required this.desk, required this.question, required this.onChanged});

  final Desk desk;
  final DeskQuestion question;
  final Future<void> Function() onChanged;

  @override
  State<DeskQuestionPanel> createState() => _DeskQuestionPanelState();
}

class _DeskQuestionPanelState extends State<DeskQuestionPanel> {
  bool _repeatsPrivate = false;

  @override
  Widget build(BuildContext context) {
    final d = widget.desk, q = widget.question, onChanged = widget.onChanged;
    final s = AgoraScope.of(context);
    final api = s.features.frontDesk;

    Future<void> go(Future<void> Function() run, [String? done]) async {
      if (await act(context, run, done: done)) await onChanged();
    }
    Future<void> write(String initial, {bool fromDraft = false}) async {
      final sent = await openScreen<Object?>(context, AnswerDeskScreen(desk: d, question: q, initial: initial,
        fromDraft: fromDraft));
      if (sent is! bool || !context.mounted) return;
      showAgoraSnack(context, [q.answered ? 'Corrected. The reader sees the new answer.' : 'Sent to the reader.',
        if (sent) onPageSoon].join(' '));
      await onChanged();
    }
    final draft = q.waiting && q.draft.isNotEmpty;
    // Readers are told whether an AI may see their question; a desk without AI answers has no drafts either.
    final aiHere = d.aiReady && d.aiAnswers;
    return Panel(title: q.text, children: [
      Quiet([q.byMember ? 'A member' : 'A visitor', if (q.createdAt != null) agoWords(q.createdAt),
        if (q.askCount > 1) 'asked ${q.askCount} times'].join(' · ')),
      if (q.waiting && _why.containsKey(q.reason)) Quiet(_why[q.reason]!),
      if (q.status == 'dismissed') Quiet(
        'You set this aside.${q.askerIgnored ? ' This reader can no longer ask here.' : ''}'),
      if (q.status == 'hidden') const Quiet('Moderators removed this from the page.'),
      if (q.waiting && !draft && aiHere && !q.aiOk) const Quiet(
        'This reader was told that no AI answers here, so the AI does not see this question.'),
      if (draft) ...[
        AiWords(q.draft, note: 'Draft. The reader has not seen it.'),
        Tags([for (final x in q.sources) Tag(x.quotable ? x.title : 'Private note: ${x.title}')], label: 'Based on'),
        if (_repeatsPrivate)
          const Notice('This draft repeats words from a private note. Read it before you send it.')
        else if (q.sources.any((x) => !x.quotable))
          const Notice('This draft is based on a private note. Check that it gives nothing away.'),
      ],
      if (q.answered) ...[
        DeskAnswer(text: q.answer, by: q.answeredBy, label: _by[q.answeredBy] ?? ''),
        Tags([Tag(q.published ? 'On the public page' : 'Only the reader sees this')]),
      ],
      Buttons([
        if (draft) ...[
          BusyButton('Send as it is', look: ButtonLook.filled,
            onPressed: () => go(() => api.approve(d.id, q.id), 'Sent to the reader.')),
          OutlinedButton(onPressed: () => write(q.draft, fromDraft: true), child: const Text('Edit first')),
          TextButton(onPressed: () => write(''), child: const Text('Write my own')),
        ] else if (q.waiting) ...[
          FilledButton(onPressed: () => write(''), child: const Text('Answer')),
          if (aiHere && q.aiOk) BusyButton('Draft with AI', busyLabel: 'Writing…',
            onPressed: () => go(() async => _repeatsPrivate = await api.draft(d.id, q.id))),
        ],
        if (q.status == 'dismissed') OutlinedButton(onPressed: () => write(''), child: const Text('Answer after all')),
        if (q.answered) ...[
          BusyButton(q.published ? 'Take off the page' : 'Show on the page', onPressed: () => go(
            () => api.publish(d.id, q.id, !q.published),
            q.published ? 'Taken off. It is gone from the public page within about a minute.' : 'Done. $onPageSoon')),
          OutlinedButton(onPressed: () => write(q.answer), child: const Text('Correct')),
        ],
        if (q.status != 'hidden') TextButton(child: const Text('More'), onPressed: () => showModalBottomSheet<void>(
          context: context, showDragHandle: true, isScrollControlled: true, builder: (sheet) {
            Widget row(String title, Future<void> Function() run) => ListTile(title: Text(title), onTap: () async {
              Navigator.pop(sheet);
              await run();
            });
            return SafeArea(child: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
              if (q.waiting) row('Set aside without an answer', () => go(() => api.dismiss(d.id, q.id), 'Set aside.')),
              if (q.status == 'resolved') row('Keep question and answer as a note', () async {
                final kept = await openScreen<Object?>(context, KeepNoteScreen(desk: d, question: q));
                if (kept == true && context.mounted) showAgoraSnack(context, 'Kept as a note.');
              }),
              if (q.waiting && s.launchFeatures.isOn(Feature.secondOpinion)) row('Ask for a second opinion',
                () => askSecondOpinion(context, contextKind: 'front_desk', contextId: q.id, question: q.text)),
              if (q.byMember) row(q.askerIgnored ? 'Take questions from this reader again'
                : 'Take no more questions from this reader', () => go(
                  () => api.ignoreAsker(d.id, q.id, !q.askerIgnored),
                  q.askerIgnored ? 'This reader can ask again.' : 'This reader can no longer ask here.')),
              row('Report to moderators', () => reportWith(context, title: 'Report this question', maxDetails: 500,
                send: (reason, details) => api.report(d.id, q.id, reason, details))),
            ])));
          })),
      ]),
    ]);
  }
}

class _WhoSees extends StatelessWidget {
  const _WhoSees({required this.value, required this.ai, required this.onChanged});

  final bool value;
  final bool ai;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) => RadioGroup<bool>(groupValue: value, onChanged: (v) => onChanged(v ?? false),
    child: Column(children: [
      const RadioListTile<bool>(value: false, contentPadding: EdgeInsets.zero, title: Text('Private note'),
        subtitle: Text('Only you and your helpers. Never shown to a reader, and never used in an automatic answer.')),
      RadioListTile<bool>(value: true, contentPadding: EdgeInsets.zero, title: const Text('Readers may see it'),
        subtitle: Text(ai ? 'The AI may answer from it and show readers its words.'
          : 'If you turn on AI answers, it may answer from this note and show readers its words.')),
    ]));
}

/// Write (or correct) an answer; optionally show it on the page and keep it as a note. Gives back whether it is on the
/// public page. [fromDraft]: it starts from the AI's draft, and the reader is told so.
class AnswerDeskScreen extends StatefulWidget {
  const AnswerDeskScreen({super.key, required this.desk, required this.question, this.initial = '', this.fromDraft = false});

  final Desk desk;
  final DeskQuestion question;
  final String initial;
  final bool fromDraft;

  @override
  State<AnswerDeskScreen> createState() => _AnswerDeskScreenState();
}

class _AnswerDeskScreenState extends State<AnswerDeskScreen> {
  late final _text = TextEditingController(text: widget.initial);
  late bool _publish = widget.question.published;
  bool _keep = false;
  bool _quotable = false;

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final replace = widget.question.answered;
    return FormPage(title: replace ? 'Correct the answer' : 'Your answer',
      action: replace ? 'Save the correction' : 'Send answer',
      check: () => _text.text.trim().isEmpty ? 'Write your answer first.' : null,
      dirty: () => _text.text.trim() != widget.initial.trim(),
      run: () async {
        await AgoraScope.of(context).features.frontDesk.answer(widget.desk.id, widget.question.id, _text.text.trim(),
          publish: _publish, saveAsNote: _keep, quotable: _quotable, replace: replace,
          fromDraft: widget.fromDraft);
        return _publish;
      },
      children: [
        Words(widget.question.text),
        Field(label: 'Your answer', controller: _text, maxLength: 4000, lines: 6),
        if (widget.fromDraft) const Quiet('The reader is told that this was written with AI help and approved by the author.'),
        if (!(replace && widget.question.published)) CheckboxListTile(contentPadding: EdgeInsets.zero, value: _publish,
          controlAffinity: ListTileControlAffinity.leading,
          title: const Text('Show question and answer on the public page'),
          onChanged: (v) => setState(() => _publish = v ?? false)),
        CheckboxListTile(contentPadding: EdgeInsets.zero, controlAffinity: ListTileControlAffinity.leading, value: _keep,
          title: const Text('Keep as a note for next time'), onChanged: (v) => setState(() => _keep = v ?? false)),
        if (_keep) _WhoSees(value: _quotable, ai: widget.desk.aiAnswers, onChanged: (v) => setState(() => _quotable = v)),
      ]);
  }
}

class KeepNoteScreen extends StatefulWidget {
  const KeepNoteScreen({super.key, required this.desk, required this.question});

  final Desk desk;
  final DeskQuestion question;

  @override
  State<KeepNoteScreen> createState() => _KeepNoteScreenState();
}

class _KeepNoteScreenState extends State<KeepNoteScreen> {
  bool _quotable = false;

  @override
  Widget build(BuildContext context) => FormPage(title: 'Keep as a note', action: 'Keep as a note', busy: 'Saving…',
    run: () async {
      await AgoraScope.of(context).features.frontDesk.saveNote(widget.desk.id, widget.question.id, quotable: _quotable);
      return true;
    },
    children: [
      Words(widget.question.text), Words(widget.question.answer, maxLines: 6),
      const SectionTitle('Who may see it?'),
      _WhoSees(value: _quotable, ai: widget.desk.aiAnswers, onChanged: (v) => setState(() => _quotable = v)),
    ]);
}
