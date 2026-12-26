import 'package:material_ui/material_ui.dart';

import '../screens/requests.dart' show openJitsi;
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'feature_forms.dart';
import 'feature_parts.dart';
import 'paper_rooms.dart' show PaperFields;
import 'paper_rooms_api.dart';

/// The journal clubs of the member's groups.
class ClubsTab extends StatelessWidget {
  const ClubsTab({super.key});

  @override
  Widget build(BuildContext context) => PagedList<ClubRow>(
    load: AgoraScope.of(context).features.paperRooms.clubs, idOf: (c) => c.id,
    empty: const EmptyNote(title: 'No journal clubs yet', text: 'A journal club belongs to one of your groups. Everyone in '
      'the group sees it, suggests papers and votes.'),
    footer: const [Padding(padding: EdgeInsets.symmetric(horizontal: 16), child: WebNote(
      "Starting a club and changing its settings is done on Agora's website, by a group's admins.",
      path: '/paper-rooms', action: 'Open Paper Rooms on the web'))],
    item: (context, c, reload) => Panel(title: c.name, onTap: () async {
      await openScreen<void>(context, ClubScreen(clubId: c.id));
      if (context.mounted) await reload();
    }, children: [
      Quiet('${c.groupName} · ${c.cadence}'),
      if (!c.active) const Tags([Tag('Ended')])
      else Text(c.nextAt == null ? 'No meeting planned yet'
        : 'Next meeting: ${dayTimeText(context, c.nextAt)}${c.nextTitle.isEmpty ? '' : ' · ${c.nextTitle}'}'),
    ]));
}

/// One club: its meetings, what it reads next, and the votes.
class ClubScreen extends StatelessWidget {
  const ClubScreen({super.key, required this.clubId});

  final String clubId;

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).features.paperRooms;
    return Scaffold(appBar: AppBar(title: const Text('Journal club')), body: AgoraLoader<PaperClub>(
      load: () => api.club(clubId), missing: 'This club is not open to you. Only people in its group can see it.',
      builder: (context, c, reload) {
        final coming = [for (final m in c.sessions) if (!m.done) m];
        final past = [for (final m in c.sessions) if (m.done) m];
        final organise = c.running && c.isOrganiser;
        Future<void> pick([ClubMeeting? m]) async {
          final done = await openScreen<Object?>(context, MeetingFormScreen(club: c, meeting: m));
          if (done != true || !context.mounted) return;
          showAgoraSnack(context, 'Saved. Everyone in the club is told.');
          await reload();
        }
        return ListView(physics: const AlwaysScrollableScrollPhysics(), padding: const EdgeInsets.symmetric(vertical: 8), children: [
          Panel(title: c.name, children: [
            Quiet('${c.groupName} · ${c.cadence} · ${countOf(c.people, 'person', 'people')}'),
            if (!c.running) Notice(c.archived ? 'This group is archived. You can read, but nothing can change.'
              : 'This club has ended.'),
            Buttons([OutlinedButton(onPressed: () => openGroupChat(context, c.groupId), child: const Text('Open the chat'))]),
            ReportContent('paperrooms:club', c.id, 'this club’s name', mine: c.isOrganiser),
          ]),
          const SectionTitle('Meetings'),
          if (coming.isEmpty) HelpText(!c.running ? 'No meetings planned.'
            : c.autoSchedule ? 'Agora will plan the next meeting soon.'
            : c.isOrganiser ? 'No meeting planned yet. Pick a time.'
            : 'No meeting planned yet. The organiser picks a time.'),
          for (final m in coming) Panel(title: dayTimeText(context, m.startAt), children: [
            Quiet(['Your time.', if (!m.suitsMe) 'Outside your usual hours.',
              if (m.people > 1) 'Suits ${m.fit} of ${m.people} people.'].join(' ')),
            Text(m.paper?.title ?? 'The paper with the most votes will be read.'),
            if (m.paper != null) Quiet(byline(m.paper!.authors, m.paper!.year)),
            Buttons([
              BusyButton('Join the video call', look: ButtonLook.filled, onPressed: () => act(context, () async {
                final url = await api.videoCall(m.id);
                if (context.mounted) await openJitsi(context, url);
              }, doing: 'join the call')),
              if (m.paper?.url case final String url when url.isNotEmpty)
                OutlinedButton(onPressed: () => openAddress(context, url), child: const Text('Read the paper')),
              if (organise) ...[
                OutlinedButton(onPressed: () => pick(m), child: const Text('Move or change')),
                TextButton(child: const Text('Cancel it'), onPressed: () async {
                  if (await confirmAndRun(context, title: 'Cancel this meeting?', body: 'Everyone is told.',
                      action: 'Cancel the meeting', cancel: 'Keep it', danger: true, run: () => api.cancelMeeting(m.id))) {
                    await reload();
                  }
                }),
              ],
            ]),
          ]),
          if (organise) Padding(padding: const EdgeInsets.symmetric(horizontal: 12), child: Buttons([
            FilledButton(onPressed: pick, child: const Text('Set a meeting')),
            if (coming.isEmpty) BusyButton('Let Agora pick', busyLabel: 'Looking…', onPressed: () async {
              var found = false;
              if (!await act(context, () async => found = await api.letAgoraPick(c.id)) || !context.mounted) return;
              showAgoraSnack(context, found ? 'The meeting is set.'
                : 'No time suits enough people. Please pick one yourself.');
              if (found) await reload();
            }),
          ])),
          const SectionTitle('Reading list'),
          if (c.queue.isEmpty) HelpText('No papers waiting.${c.running ? ' Suggest one below.' : ''}'),
          for (final q in c.queue) Panel(title: q.paper.title,
            onTap: q.paper.url.isEmpty ? null : () => openAddress(context, q.paper.url), children: [
              Quiet(byline(q.paper.authors, q.paper.year)),
              Quiet('Suggested by ${q.by == 'You' ? 'you' : q.by}'),
              Buttons([
                BusyButton('${q.voted ? 'Voted' : 'Vote'} · ${q.votes}',
                  semanticsLabel: '${q.voted ? 'Take back my vote for' : 'Vote for'} ${q.paper.title}, '
                    '${countOf(q.votes, 'vote', 'votes')}',
                  look: q.voted ? ButtonLook.filled : ButtonLook.outlined, onPressed: !c.running ? null : () async {
                    if (await act(context, () => api.vote(q.id, !q.voted))) await reload();
                  }),
                if (q.canRemove && c.running) TextButton(child: const Text('Remove'), onPressed: () async {
                  if (await confirmAndRun(context, title: 'Remove this paper?', action: 'Remove', danger: true,
                      run: () => api.removePaper(q.id))) {
                    await reload();
                  }
                }),
              ]),
              ReportContent('paperrooms:paper', q.id, 'this paper', mine: q.by == 'You'),
            ]),
          if (c.running) ...[
            Padding(padding: const EdgeInsets.all(12), child: OutlinedButton(child: const Text('Suggest a paper'),
              onPressed: () async {
                final done = await openScreen<Object?>(context, SuggestPaperScreen(clubId: c.id));
                if (done == true && context.mounted) {
                  showAgoraSnack(context, 'Added to the reading list.');
                  await reload();
                }
              })),
            SwitchListTile(value: !c.muted, title: const Text('Remind me about meetings'),
              subtitle: const Text('A day before and an hour before.'), onChanged: (on) async {
                if (await act(context, () => api.muteReminders(c.id, !on), done: 'Saved.')) await reload();
              }),
          ],
          if (past.isNotEmpty) ExpansionTile(title: const Text('Earlier meetings'), children: [
            for (final m in past) ListTile(title: Text(m.paper?.title ?? 'No paper'),
              subtitle: Text(dayTimeText(context, m.startAt)))]),
        ]);
      }));
  }
}

class SuggestPaperScreen extends StatefulWidget {
  const SuggestPaperScreen({super.key, required this.clubId});

  final String clubId;

  @override
  State<SuggestPaperScreen> createState() => _SuggestPaperScreenState();
}

class _SuggestPaperScreenState extends State<SuggestPaperScreen> {
  final _id = TextEditingController();
  final _typed = PaperFields();
  bool _typing = false;

  @override
  void dispose() {
    _id.dispose();
    _typed.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormPage(title: 'Suggest a paper', action: 'Add', busy: 'Adding…',
    check: () => _typing ? _typed.problem() : _id.text.trim().isEmpty ? 'Name the paper first.' : null,
    run: () async {
      await AgoraScope.of(context).features.paperRooms.suggest(widget.clubId,
        identifier: _typing ? null : _id.text.trim(), details: _typing ? _typed.paper : null);
      return true;
    },
    children: [
      if (_typing) ..._typed.build()
      else Field(label: 'Link, DOI or arXiv number', controller: _id, maxLength: 300, keyboard: TextInputType.url),
      TextButton(onPressed: () => setState(() => _typing = !_typing),
        child: Text(_typing ? 'It has a link' : 'It has no link')),
    ]);
}

/// Pick when to meet (and what to read): times that suit most people, or any day and time.
class MeetingFormScreen extends StatefulWidget {
  const MeetingFormScreen({super.key, required this.club, this.meeting});

  final PaperClub club;
  final ClubMeeting? meeting;

  @override
  State<MeetingFormScreen> createState() => _MeetingFormScreenState();
}

class _MeetingFormScreenState extends State<MeetingFormScreen> {
  late DateTime _at;
  String _paper = '';
  Future<List<MeetingTime>>? _times;

  @override
  void initState() {
    super.initState();
    final week = DateTime.now().add(const Duration(days: 7));
    _at = widget.meeting?.startAt?.toLocal() ?? DateTime(week.year, week.month, week.day, 15);
  }

  Future<void> _pickDay() async {
    final today = DateTime.now();
    final d = await showDatePicker(context: context, initialDate: _at.isBefore(today) ? today : _at,
      firstDate: DateTime(today.year, today.month, today.day), lastDate: today.add(const Duration(days: 365)));
    if (d != null) setState(() => _at = DateTime(d.year, d.month, d.day, _at.hour, _at.minute));
  }

  Future<void> _pickTime() async {
    final t = await showTimePicker(context: context, initialTime: TimeOfDay.fromDateTime(_at));
    if (t != null) setState(() => _at = DateTime(_at.year, _at.month, _at.day, t.hour, t.minute));
  }

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).features.paperRooms;
    final m = widget.meeting;
    return FormPage(title: m == null ? 'Set a meeting' : 'Change the meeting', busy: 'Saving…',
      action: m == null ? 'Set the meeting' : 'Save',
      check: () => _at.isBefore(DateTime.now()) ? 'That time has passed.' : null,
      run: () async {
        final paper = _paper.isEmpty ? null : _paper;
        await (m == null ? api.setMeeting(widget.club.id, _at, paperId: paper) : api.moveMeeting(m.id, _at, paperId: paper));
        return true;
      },
      children: [
        const Text('Everyone in the club gets a notification.'),
        ListTile(contentPadding: EdgeInsets.zero, leading: const Icon(Icons.event_outlined), title: const Text('Day'),
          subtitle: Text(MaterialLocalizations.of(context).formatFullDate(_at)), onTap: _pickDay),
        ListTile(contentPadding: EdgeInsets.zero, leading: const Icon(Icons.schedule), title: const Text('Time (yours)'),
          subtitle: Text(TimeOfDay.fromDateTime(_at).format(context)), onTap: _pickTime),
        FutureBuilder<List<MeetingTime>>(future: _times ??= api.times(widget.club.id), builder: (context, snap) {
          if (snap.hasError) return const Quiet('Suggested times did not load. You can still pick one yourself.');
          final times = snap.data;
          if (times == null) return const Quiet('Looking for times that suit most people…');
          if (times.isEmpty) return const Quiet("No time suits everyone's day. Pick one yourself.");
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const SectionTitle('Times that suit most people'),
            for (final t in times) ListTile(contentPadding: EdgeInsets.zero, title: Text(dayTimeText(context, t.at)),
              subtitle: Text('${t.suits} of ${t.people}${t.suitsMe ? '' : ', not you'}'),
              selected: t.at.isAtSameMomentAs(_at),
              trailing: t.at.isAtSameMomentAs(_at) ? const Icon(Icons.check, semanticLabel: 'Chosen') : null,
              onTap: () => setState(() => _at = t.at.toLocal())),
          ]);
        }),
        if (widget.club.queue.isNotEmpty) Choice<String>(label: 'Paper', value: _paper,
          options: {'': m?.paper?.title ?? 'The one with the most votes',
            for (final q in widget.club.queue) q.id: q.paper.title}, onChanged: (v) => setState(() => _paper = v)),
      ]);
  }
}
