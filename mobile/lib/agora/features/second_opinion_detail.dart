import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../services.dart';
import '../screens/questions_ask.dart' show AskQuestionScreen;
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'feature_forms.dart';
import 'feature_parts.dart';
import 'second_opinion.dart' show askSecondOpinion;
import 'second_opinion_api.dart';

String opinionState(String state) => switch (state) {
  'team' => 'Asking teammates', 'experts' => 'Asking experts', 'claimed' => 'Being answered',
  'answered' => 'Answer ready', 'accepted' => 'Accepted', 'rejected' => 'Refused',
  'expired' => 'No one was available', 'cancelled' => 'Cancelled', _ => 'Closed'};

String _ended(String? why) => switch (why) {
  'everyone_declined' => 'Everyone we asked passed on it.', 'no_one_claimed' => 'No one took it in time.',
  'deadline' => 'Your time limit ran out.', _ => 'There was no teammate or verified expert we could ask.'};

const _history = {'escalated': 'You asked', 'step_team': 'Sent to teammates', 'step_experts': 'Sent to verified experts',
  'claimed': 'Someone took it', 'declined': 'Someone passed', 'released': 'Given back',
  'no_show': 'No answer in time, sent out again', 'answered': 'Answer received', 'accepted': 'Accepted',
  'rejected': 'Refused', 'rated': 'Rated', 'cancelled': 'Cancelled', 'expired': 'Ended without an answer',
  'reported': 'You reported it'};

/// One question: the member who asked decides on the answer; someone who was asked can take it and answer.
class OpinionScreen extends StatelessWidget {
  const OpinionScreen({super.key, required this.opinionId});

  final String opinionId;

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).features.secondOpinion;
    return Scaffold(appBar: AppBar(title: const Text('Second opinion')), body: AgoraLoader<Opinion>(
      load: () => api.get(opinionId), missing: "This question is closed, or it isn't shared with you.",
      builder: (context, e, reload) {
        Future<void> go(Future<void> Function() run, String done) async {
          await act(context, run, done: done);
          // Also after a refusal: the state has often moved on (someone else took it).
          if (context.mounted) await reload();
        }
        final a = e.answer;
        return ListView(physics: const AlwaysScrollableScrollPhysics(), padding: const EdgeInsets.symmetric(vertical: 8),
          children: [
            Panel(title: 'The question', children: [
              Tags([Tag(opinionState(e.state), strong: true), if (e.confidential) const Tag('Confidential')]),
              ReadText(e.question),
              if (e.closedNote != null) Quiet(e.closedNote!),
              if (e.createdAt != null) Quiet('Asked ${agoWords(e.createdAt)}'),
            ]),
            if (e.role == 'requester') ...[
              if (e.stepDeadline != null && const {'team', 'experts', 'claimed'}.contains(e.state)) _pad(Text(
                '${e.state == 'claimed' ? 'They have until' : 'This step lasts until'} '
                '${dayTimeText(context, e.stepDeadline)}.')),
              if (a != null) _AnswerPanel(a),
              if (e.can('accept')) _decision(context, api, e, go),
              if (e.autoAccepted) _pad(const Quiet('Accepted automatically after three days without a reply.')),
              if (e.can('helpful')) _Rate(opinion: e, go: go),
              if (const {'expired', 'cancelled', 'rejected'}.contains(e.state)) _next(context, e),
              if (e.can('cancel')) _pad(OutlinedButton(child: const Text('Cancel question'), onPressed: () async {
                if (await confirmAndRun(context, title: 'Stop asking for an answer?', action: 'Cancel it',
                    cancel: 'Keep asking', danger: true, run: () => api.cancel(e.id))) {
                  await reload();
                }
              })),
              _History(key: ValueKey(e.state), opinionId: e.id),
            ] else ...[
              if (e.state == 'closed')
                _pad(const Text('Someone else took it, or it ended. There is nothing to do.')),
              if (e.can('claim')) _Claim(opinion: e, go: go),
              if (e.can('answer')) Panel(title: 'You took this question', children: [
                if (e.stepDeadline != null) Text('Answer by ${dayTimeText(context, e.stepDeadline)}.'),
                Buttons([
                  FilledButton(child: const Text('Write your answer'), onPressed: () async {
                    final sent = await openScreen<Object?>(context, AnswerOpinionScreen(opinion: e));
                    if (sent == true && context.mounted) showAgoraSnack(context, 'Answer sent.');
                    if (context.mounted) await reload();
                  }),
                  if (e.can('release')) TextButton(child: const Text('Give it back'), onPressed: () async {
                    if (await confirmAndRun(context, title: 'Let someone else answer?', action: 'Give it back',
                        run: () => api.release(e.id))) {
                      await reload();
                    }
                  }),
                ]),
              ]),
              if (e.role == 'helper' && a != null) _AnswerPanel(a, mine: true),
            ],
            if (e.can('report')) _pad(Align(alignment: AlignmentDirectional.centerStart, child: TextButton(
              onPressed: () => reportWith(context, title: 'Report this question', maxDetails: 1800,
                send: (reason, details) => api.report(e.id, reason, details)),
              child: const Text('Report')))),
          ]);
      }));
  }

  static Widget _pad(Widget child) => Padding(padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6), child: child);

  Widget _decision(BuildContext context, SecondOpinionApi api, Opinion e,
      Future<void> Function(Future<void> Function() run, String done) go) => Panel(title: 'Your decision', children: [
    Text('Did this answer your question?${e.reviewUntil == null ? ''
      : ' If you do nothing, it counts as accepted on ${dayTimeText(context, e.reviewUntil)}.'}'),
    Buttons([
      BusyButton('Accept', look: ButtonLook.filled, onPressed: () => go(() => api.decide(e.id, accepted: true), 'Accepted.')),
      OutlinedButton(child: const Text('Refuse'), onPressed: () async {
        final sent = await writeText(context, title: 'Refuse this answer', label: 'Why? (optional)',
          action: 'Refuse answer', maxLength: 2000, run: (why) => api.decide(e.id, accepted: false, reason: why));
        if (sent) await go(() async {}, 'Refused.');
      }),
    ]),
  ]);

  Widget _next(BuildContext context, Opinion e) => Panel(title: 'What next?', children: [
    if (e.state == 'expired') Text(_ended(e.endedWhy)),
    Quiet('Ask again with more time or a wider net, or post it to Q&A yourself. Nothing is posted for '
      'you${e.confidential ? ', and this question is confidential: remove anything private first' : ''}.'),
    Buttons([
      FilledButton(onPressed: () => askSecondOpinion(context, question: e.question), child: const Text('Ask again')),
      OutlinedButton(child: const Text('Copy question'), onPressed: () async {
        await Clipboard.setData(ClipboardData(text: e.question));
        if (context.mounted) showAgoraSnack(context, 'Question copied.');
      }),
      OutlinedButton(
        onPressed: () => openScreen<Object?>(context, const AskQuestionScreen()), child: const Text('Write a Q&A post')),
    ]),
  ]);
}

/// The one-time rating. It names nobody unless the member chooses to sign a thank-you.
class _Rate extends StatefulWidget {
  const _Rate({required this.opinion, required this.go});

  final Opinion opinion;
  final Future<void> Function(Future<void> Function() run, String done) go;

  @override
  State<_Rate> createState() => _RateState();
}

class _RateState extends State<_Rate> {
  bool _named = false;

  @override
  Widget build(BuildContext context) {
    final e = widget.opinion;
    final api = AgoraScope.of(context).features.secondOpinion;
    return Panel(title: 'Was it helpful?', children: [
      const Quiet('They see that it helped, not who asked.'),
      SwitchListTile(contentPadding: EdgeInsets.zero, value: _named, title: const Text('Thank them with my name'),
        subtitle: const Text('Puts a thank-you from you on their profile. They then know the question was yours.'),
        onChanged: (v) => setState(() => _named = v)),
      Buttons([
        BusyButton('Yes, it helped', onPressed: () => widget.go(() => api.helpful(e.id, true, showName: _named), 'Thanks noted.')),
        BusyButton('Not really', look: ButtonLook.text,
          onPressed: () => widget.go(() => api.helpful(e.id, false), 'Noted.')),
      ]),
    ]);
  }
}

class _AnswerPanel extends StatelessWidget {
  const _AnswerPanel(this.answer, {this.mine = false});

  final OpinionAnswer answer;
  final bool mine;

  @override
  Widget build(BuildContext context) {
    final a = answer;
    return Panel(title: mine ? 'Your answer' : 'Answer', children: [
      if (!mine) PersonRowTile(userId: a.userId, name: a.name, subtitle: [
        if (a.step == 'team') 'A teammate' else if (a.verified) 'A verified expert',
        if (a.relevantWorks > 0) countOf(a.relevantWorks, 'related paper', 'related papers')].join(' · ')),
      ReadText(a.text),
      if (a.confidence != null) Quiet('How sure: ${(a.confidence! * 100).round()}%'),
      if (a.references.isNotEmpty) Facts([('Sources', a.references.join('\n'))]),
      if (!mine) const Notice("A person's opinion to check, not professional, medical or legal advice."),
    ]);
  }
}

class _Claim extends StatefulWidget {
  const _Claim({required this.opinion, required this.go});

  final Opinion opinion;
  final Future<void> Function(Future<void> Function() run, String done) go;

  @override
  State<_Claim> createState() => _ClaimState();
}

class _ClaimState extends State<_Claim> {
  bool _agree = false;

  @override
  Widget build(BuildContext context) {
    final e = widget.opinion;
    final api = AgoraScope.of(context).features.secondOpinion;
    return Panel(title: 'Can you answer it?', children: [
      if (e.mustAgree) CheckboxListTile(contentPadding: EdgeInsets.zero, value: _agree,
        controlAffinity: ListTileControlAffinity.leading, title: const Text('I will keep what I read confidential'),
        onChanged: (v) => setState(() => _agree = v ?? false)),
      const Quiet('If you take it, you have two hours to answer. First to take it gets it.'),
      Buttons([
        BusyButton("I'll answer", look: ButtonLook.filled, onPressed: e.mustAgree && !_agree ? null
          : () => widget.go(() => api.claim(e.id, agree: _agree), 'It is yours.')),
        BusyButton('Not for me', onPressed: () => widget.go(() => api.decline(e.id), 'Passed.')),
      ]),
    ]);
  }
}

class AnswerOpinionScreen extends StatefulWidget {
  const AnswerOpinionScreen({super.key, required this.opinion});

  final Opinion opinion;

  @override
  State<AnswerOpinionScreen> createState() => _AnswerOpinionScreenState();
}

class _AnswerOpinionScreenState extends State<AnswerOpinionScreen> {
  final _text = TextEditingController(), _sources = TextEditingController();
  int _sure = 0;

  @override
  void dispose() {
    _text.dispose();
    _sources.dispose();
    super.dispose();
  }

  List<String> get _references =>
    [for (final l in _sources.text.split('\n')) if (l.trim().isNotEmpty) l.trim()];

  @override
  Widget build(BuildContext context) => FormPage(title: 'Your answer', action: 'Send answer',
    check: () => _text.text.trim().isEmpty ? 'Write your answer first.'
      : _references.any((r) => r.length > 500) ? 'One source is too long. Keep each to one line.'
      : _references.length > 20 ? 'Name at most 20 sources.' : null,
    dirty: () => _text.text.trim().isNotEmpty,
    run: () async {
      await AgoraScope.of(context).features.secondOpinion.answer(widget.opinion.id, _text.text.trim(),
        confidence: _sure == 0 ? null : _sure / 100, references: _references);
      return true;
    },
    children: [
      Words(widget.opinion.question),
      Field(label: 'Your answer', controller: _text, maxLength: 20000, lines: 8),
      Choice<int>(label: 'How sure are you?', value: _sure, onChanged: (v) => setState(() => _sure = v),
        options: const {0: 'Prefer not to say', 90: 'Very sure', 70: 'Fairly sure', 40: 'A guess'}),
      Field(label: 'Sources (optional, one per line)', controller: _sources, maxLength: 10000, lines: 3),
    ]);
}

/// What happened so far. A side matter: when it does not load, it is simply not there.
class _History extends StatefulWidget {
  const _History({super.key, required this.opinionId});

  final String opinionId;

  @override
  State<_History> createState() => _HistoryState();
}

class _HistoryState extends State<_History> {
  Future<List<({String action, DateTime? at})>>? _rows;

  @override
  Widget build(BuildContext context) => FutureBuilder(
    future: _rows ??= AgoraScope.of(context).features.secondOpinion.history(widget.opinionId),
    builder: (context, snap) => (snap.data ?? const []).isEmpty ? const SizedBox.shrink()
      : ExpansionTile(title: const Text('History'), children: [for (final r in snap.data!) ListTile(dense: true,
          title: Text(_history[r.action] ?? 'Updated'), subtitle: Text(agoWords(r.at)))]));
}
