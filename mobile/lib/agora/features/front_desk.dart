import 'package:material_ui/material_ui.dart';

import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'feature_forms.dart';
import 'feature_parts.dart';
import 'front_desk_api.dart';
import 'front_desk_question.dart';

const _deskStatus = {'active': 'Open', 'pending_verification': 'Waiting for proof', 'taken_down': 'Taken down',
  'superseded': 'Replaced'};

/// Front Desk: readers ask about a paper, its author answers.
class FrontDeskScreen extends StatelessWidget {
  const FrontDeskScreen({super.key, this.initialTab = 0});

  static const askedTab = 1;

  final int initialTab;

  @override
  Widget build(BuildContext context) => ToolTabs(title: 'Front Desk', initial: initialTab, tabs: const [
    ('My desks', _Desks()), ('What I asked', _Asked())]);
}

class _Desks extends StatelessWidget {
  const _Desks();

  @override
  Widget build(BuildContext context) {
    final s = AgoraScope.of(context);
    final api = s.features.frontDesk;
    return AgoraLoader<List<Desk>>(load: api.mine, builder: (context, desks, reload) {
      final mine = [for (final d in desks) if (d.role != 'invited') d];
      Future<void> show(Desk d) async {
        await openScreen<void>(context, DeskScreen(deskId: d.id));
        if (context.mounted) await reload();
      }
      Future<void> open() async {
        final made = await openScreen<Object?>(context, const OpenDeskScreen());
        if (made is Desk && context.mounted) await show(made);
      }
      return ListView(physics: const AlwaysScrollableScrollPhysics(), padding: const EdgeInsets.symmetric(vertical: 6), children: [
        for (final d in desks) if (d.role == 'invited') Panel(title: 'Help with ${d.title}?', children: [
          Text('${d.owner} asks you to help answer readers of this paper.'),
          const Quiet('You would see the questions and all notes, private ones too. You can leave at any time.'),
          Buttons([
            BusyButton('Accept', look: ButtonLook.filled, onPressed: () async {
              if (await act(context, () => api.accept(d.id), done: 'You can now help on this desk.')) await reload();
            }),
            BusyButton('No thanks', onPressed: () async {
              if (await act(context, () async => api.leave(d.id, (await s.agora.me()).userId))) await reload();
            }),
          ]),
        ]),
        if (mine.isEmpty) EmptyNote(title: 'No desk yet', text: 'Open one for a paper you wrote. Readers can then ask '
          'you what the paper left out, and the best answers stay on its page.',
          action: FilledButton(onPressed: open, child: const Text('Open a desk'))),
        for (final d in mine) Panel(title: d.title, onTap: () => show(d), children: [
          Quiet(byline(d.authors, d.year)),
          Tags([Tag(_deskStatus[d.status] ?? 'Closed'),
            if (d.away && d.status == 'active') const Tag('You are away'), if (d.role == 'helper') const Tag('You help')]),
          if (d.waiting > 0) Text(d.waiting == 1 ? '1 question waits for you' : '${d.waiting} questions wait for you'),
        ]),
        if (mine.isNotEmpty) Padding(padding: const EdgeInsets.all(12),
          child: OutlinedButton(onPressed: open, child: const Text('Open another desk'))),
      ]);
    });
  }
}

class OpenDeskScreen extends StatefulWidget {
  const OpenDeskScreen({super.key});

  @override
  State<OpenDeskScreen> createState() => _OpenDeskScreenState();
}

class _OpenDeskScreenState extends State<OpenDeskScreen> {
  final _paper = TextEditingController();

  @override
  void dispose() {
    _paper.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormPage(title: 'Open a desk', action: 'Open the desk',
    busy: 'Looking up the paper…', check: () => _paper.text.trim().isEmpty ? 'Name your paper first.' : null,
    run: () => AgoraScope.of(context).features.frontDesk.open(_paper.text.trim()),
    children: [Field(label: 'Your paper', controller: _paper, maxLength: 400, hint: '10.1234/example or arXiv:2601.01234',
      helper: 'A DOI, an arXiv number, or a link to the paper. The page opens once we can see that you are one of its '
        'authors.')]);
}

class _Asked extends StatelessWidget {
  const _Asked();

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).features.frontDesk;
    return PagedList<AskedQuestion>(load: api.asked, idOf: (q) => q.id,
      empty: const EmptyNote(title: 'You have not asked anything yet',
        text: 'Papers with a desk have a public page. Ask there, and the answer shows up here.'),
      item: (context, q, reload) => Panel(title: q.question, children: [
        Quiet([q.title, if (q.askedAt != null) agoWords(q.askedAt)].join(' · ')),
        if (q.answered) DeskAnswer(text: q.answer, by: q.answeredBy, label: q.label) else Quiet(q.message),
        Buttons([
          if (q.status == 'escalated') TextButton(child: const Text('Take back'), onPressed: () async {
            if (await confirmAndRun(context, title: 'Delete this question?', action: 'Delete', danger: true,
                run: () => api.takeBack(q))) {
              await reload();
            }
          }),
        ]),
      ]));
  }
}

const _queues = {'escalated': 'Waiting', 'resolved': 'Answered', 'answered': 'Answered by AI', 'dismissed': 'Set aside'};
const _emptyQueue = {
  'escalated': ('Nothing waits for you', 'New questions show up here, the longest wait first.'),
  'resolved': ('No answers yet', 'Questions you answered or approved show up here.'),
  'answered': ('No AI answers', 'Answers the AI gave by itself show up here, so you can check and correct them.'),
  'dismissed': ('Nothing set aside', 'Questions you chose not to answer. You can still answer them later.')};

/// One desk as its owner or a helper runs it from the phone.
class DeskScreen extends StatefulWidget {
  const DeskScreen({super.key, required this.deskId, this.initialTab = 0});

  final int initialTab;

  final String deskId;

  @override
  State<DeskScreen> createState() => _DeskScreenState();
}

class _DeskScreenState extends State<DeskScreen> {
  String _queue = 'escalated';

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).features.frontDesk;
    return Scaffold(appBar: AppBar(title: const Text('Desk')), body: AgoraLoader<Desk>(
      load: () => api.desk(widget.deskId),
      missing: 'This desk is not here. It may have been closed, or you no longer help on it.',
      builder: (context, d, reload) => TabbedBody(initial: widget.initialTab, tabs: [
        (d.waiting > 0 ? 'Questions (${d.waiting})' : 'Questions', Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          SingleChildScrollView(scrollDirection: Axis.horizontal, padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
            child: Row(spacing: 8, children: [for (final f in _queues.entries) if (f.key != 'answered' || d.showsAi)
              ChoiceChip(label: Text(f.value), selected: _queue == f.key,
                onSelected: (_) => setState(() => _queue = f.key))])),
          Expanded(child: PagedList<DeskQuestion>(key: ValueKey(_queue), idOf: (q) => q.id,
            load: (offset) => api.questions(d.id, _queue, offset),
            empty: EmptyNote(title: _emptyQueue[_queue]!.$1, text: _emptyQueue[_queue]!.$2),
            item: (context, q, again) => DeskQuestionPanel(desk: d, question: q, onChanged: () async {
              await again();
              await reload();
            }))),
        ])),
        ('Desk', RefreshIndicator(onRefresh: reload, child: _DeskPage(desk: d, reload: reload))),
      ])));
  }
}

class _DeskPage extends StatelessWidget {
  const _DeskPage({required this.desk, required this.reload});

  final Desk desk;
  final Future<void> Function() reload;

  @override
  Widget build(BuildContext context) {
    final d = desk;
    final s = AgoraScope.of(context);
    final api = s.features.frontDesk;
    Future<void> save({bool? away, String? message, bool? daily}) async {
      if (await act(context, () => api.change(d.id, away: away, awayMessage: message, daily: daily), done: 'Saved.')) {
        await reload();
      }
    }
    return ListView(physics: const AlwaysScrollableScrollPhysics(), padding: const EdgeInsets.symmetric(vertical: 6), children: [
      Panel(title: d.title, children: [
        Quiet(byline(d.authors, d.year)),
        Tags([Tag(_deskStatus[d.status] ?? 'Closed', strong: d.status != 'active')]),
        ...switch (d.status) {
          'active' => [WebNote('Readers see the page and ask there.', path: '/desk/${Uri.encodeComponent(d.slug)}',
            action: 'See the public page')],
          'taken_down' => [const Text("Agora's moderators took this page down. Your notes are still there. Write to "
            'support if you think this is a mistake.')],
          'superseded' => [const Text('An author of this paper confirmed their ORCID iD and opened its desk, so this one '
            'is no longer public. Your notes are only yours.')],
          _ => [
            const Text('The page is not public yet. We could not see that you wrote this paper.'),
            const Quiet('The proof is your ORCID iD: connect ORCID, make sure the paper is on your ORCID record, then '
              'check again. If you cannot, a moderator will look at it.'),
            if (d.role == 'owner') Buttons([BusyButton('Check again', busyLabel: 'Checking…', onPressed: () async {
              Desk? now;
              if (await act(context, () async => now = await api.open(d.paper)) && context.mounted) {
                showAgoraSnack(context, now!.status == 'active' ? 'Confirmed. Your desk is open.'
                  : 'Still no match. Is the paper on your ORCID record?');
                await reload();
              }
            })]),
          ],
        },
      ]),
      if (d.role == 'owner') Panel(title: 'You', children: [
        SwitchListTile(key: const Key('desk-away'), contentPadding: EdgeInsets.zero, value: d.away,
          title: const Text('I am away'), subtitle: const Text('Readers see your message. Questions wait, and you hear '
            'about them when you are back.'), onChanged: (v) => save(away: v)),
        if (d.away) ...[
          Facts([('Message for readers', d.awayMessage)]),
          Buttons([OutlinedButton(child: Text(d.awayMessage.isEmpty ? 'Write a message' : 'Change the message'),
            onPressed: () async {
              if (await writeText(context, title: 'Message for readers', label: 'Message', action: 'Save message',
                  maxLength: 500, initial: d.awayMessage, hint: 'On fieldwork until September.',
                  run: (text) => api.change(d.id, awayMessage: text))) {
                await reload();
              }
            })]),
        ],
        SwitchListTile(contentPadding: EdgeInsets.zero, value: d.daily, title: const Text('One summary a day'),
          subtitle: const Text('Off: you hear about each new question right away.'), onChanged: (v) => save(daily: v)),
        if ((d.daily || d.away) && d.waiting > 0) Buttons([BusyButton('Send me a summary now', onPressed: () async {
          var sent = 0;
          if (await act(context, () async => sent = await api.sendSummary(d.id)) && context.mounted) {
            showAgoraSnack(context, sent > 0 ? 'Sent to your notifications.' : 'Nothing new since the last summary.');
          }
        })]),
      ]) else Panel(title: 'You help here', children: [
        Text('${d.owner} decides how this desk works.'),
        Buttons([TextButton(child: const Text('Stop helping'), onPressed: () async {
          final left = await confirmAndRun(context, title: 'Leave this desk?', action: 'Leave', danger: true,
            run: () async => api.leave(d.id, (await s.agora.me()).userId));
          if (left && context.mounted) Navigator.pop(context);
        })]),
      ]),
      Panel(title: 'On the website', children: [WebNote(d.role == 'owner'
        ? "Notes, AI answers, helpers and closing the desk are on Agora's website."
        : "The desk's notes are on Agora's website.", path: '/front-desk', action: 'Open Front Desk on the web')]),
    ]);
  }
}
