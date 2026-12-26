import 'package:material_ui/material_ui.dart';

import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'feature_parts.dart';
import 'missing_piece_api.dart';
import 'missing_piece_post.dart';
import 'missing_piece_request.dart';

/// Missing Piece: say what your project lacks, and answer the people whose missing piece may be you.
class MissingPieceScreen extends StatefulWidget {
  const MissingPieceScreen({super.key, this.initialTab = 0});

  static const teamsTab = 3;

  final int initialTab;

  @override
  State<MissingPieceScreen> createState() => _MissingPieceScreenState();
}

class _MissingPieceScreenState extends State<MissingPieceScreen> {
  int _version = 0;

  Future<void> _post() async {
    final made = await openScreen<Object?>(context, const PostPieceScreen());
    if (made is! PieceRequest || !mounted) return;
    setState(() => _version++);
    await openScreen<void>(context, PieceRequestScreen(requestId: made.id));
    if (mounted) setState(() => _version++);
  }

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).features.missingPiece;
    return ToolTabs(title: 'Missing Piece', initial: widget.initialTab,
      button: FloatingActionButton.extended(onPressed: _post, icon: const Icon(Icons.add), label: const Text('Ask')),
      tabs: [
        ('For you', _RequestList(key: ValueKey('in$_version'), load: api.inbox, answers: true, empty: const EmptyNote(
          title: 'Nobody is missing your skill right now',
          text: 'When someone needs what you know, their request appears here and you get a notification.'))),
        ('My requests', _RequestList(key: ValueKey('mine$_version'), load: api.mine, empty: EmptyNote(
          title: 'You have not asked for anything yet',
          text: 'Say what your project is missing. We ask up to five members whose work fits.',
          action: FilledButton(onPressed: _post, child: const Text('Post a missing piece'))))),
        ('Open board', _RequestList(key: ValueKey('board$_version'), load: api.board, answers: true,
          header: const [HelpText('Requests anyone may answer. Offer to help if one fits you.')],
          empty: const EmptyNote(title: 'The board is empty',
            text: 'Requests appear here when the author chose to show them to everyone.'))),
        ('Teams', const _Teams()),
        ('Settings', const _Pings()),
      ]);
  }
}

class _RequestList extends StatelessWidget {
  const _RequestList({super.key, required this.load, required this.empty, this.answers = false, this.header = const []});

  final Future<(List<PieceRequest>, bool)> Function(int offset) load;
  final Widget empty;
  final bool answers;
  final List<Widget> header;

  @override
  Widget build(BuildContext context) => PagedList<PieceRequest>(load: load, idOf: (r) => r.id, header: header, empty: empty,
    item: (context, r, reload) => Panel(title: r.title, onTap: () async {
      await openScreen<void>(context, PieceRequestScreen(requestId: r.id));
      if (context.mounted) await reload();
    }, children: [
      Tags([Tag(pieceStatus(r), strong: r.myStatus == 'pinged' || r.helping > 0 && r.open)]),
      Quiet(pieceMeta(r)),
      Words(r.description, maxLines: 4),
      Tags([for (final s in r.skills) Tag(s)], label: 'Skills needed'),
      if (r.why.isNotEmpty && r.myStatus == 'pinged') Quiet('Why you: ${r.why}'),
      if (r.mine && r.open) Text(r.helping > 0 ? '${countOf(r.helping, 'person', 'people')} offered to help'
        : r.asked > 0 ? 'Asked ${countOf(r.asked, 'person', 'people')}. No offer yet.'
        : 'Nobody asked yet. We keep looking.'),
      if (answers && !r.mine) PieceAnswers(request: r, onChanged: reload),
    ]));
}

const _oppKinds = {'grant': 'Grant', 'conference': 'Conference', 'postdoc': 'Postdoc', 'job': 'Job'};
const _teamAnswers = {'invited': 'Waiting', 'accepted': 'Joined', 'declined': 'Said no'};

class _Teams extends StatelessWidget {
  const _Teams();

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).features.missingPiece;
    Future<void> answer(TeamInvite i, bool yes, Future<void> Function() reload) async {
      if (await act(context, () => api.answerTeam(i.id, yes), done: yes
          ? "You joined ${i.inviterName}'s team. Its group is in your chats." : 'Declined. They see it in their team list.')) {
        await reload();
      }
    }
    Future<void> interested(TeamAsk a, bool yes, Future<void> Function() reload) async {
      if (await act(context, () => api.answerAsk(a.id, yes), done: yes
          ? '${a.askerName} now sees your name and can invite you.' : 'Taken off your list. They are not told.')) {
        await reload();
      }
    }
    return AgoraLoader<(List<TeamInvite>, List<TeamAsk>, List<SentAsk>, List<PieceTeam>)>(
      load: () async => (await api.teamInvites(), await api.teamAsks(), await api.asksSent(), await api.teams()),
      builder: (context, data, reload) {
        final (invites, asks, sent, teams) = data;
        return ListView(physics: const AlwaysScrollableScrollPhysics(), padding: const EdgeInsets.only(bottom: 96), children: [
          if (invites.isEmpty && asks.isEmpty) const EmptyNote(title: 'No team invites',
            text: 'When someone wants you on a team for a grant, a conference or a job call, you answer here.'),
          for (final i in invites) Panel(title: i.title.isEmpty ? 'A shared project' : i.title, children: [
            PersonRowTile(userId: i.inviterId, name: i.inviterName,
              subtitle: 'Wants you on a team · ${agoWords(i.createdAt)}'),
            Quiet([?_oppKinds[i.kind], if (i.deadline != null) 'Deadline ${dayText(i.deadline)}'].join(' · ')),
            if (i.url.isNotEmpty) Align(alignment: AlignmentDirectional.centerStart, child: TextButton.icon(
              icon: const Icon(Icons.open_in_new_rounded, size: 18), label: const Text('Read the call'),
              onPressed: () => openAddress(context, i.url))),
            Buttons([
              BusyButton('Join the team', look: ButtonLook.filled, onPressed: () => answer(i, true, reload)),
              BusyButton('Decline', onPressed: () => answer(i, false, reload)),
            ]),
          ]),
          if (asks.isNotEmpty) ...[
            const SectionTitle('Would you be interested?'),
            const HelpText('These people look for a team and your work fits. They do not know that you were asked.'),
          ],
          for (final a in asks) Panel(title: a.title, children: [
            PersonRowTile(userId: a.askerId, name: a.askerName,
              subtitle: 'Is looking for a team · ${agoWords(a.createdAt)}'),
            Quiet([?_oppKinds[a.kind], if (a.deadline != null) 'Deadline ${dayText(a.deadline)}'].join(' · ')),
            if (a.description.isNotEmpty) Words(a.description, maxLines: 4),
            if (a.why.isNotEmpty) Quiet('Why you: ${a.why}'),
            if (a.url.isNotEmpty) Align(alignment: AlignmentDirectional.centerStart, child: TextButton.icon(
              icon: const Icon(Icons.open_in_new_rounded, size: 18), label: const Text('Read the call'),
              onPressed: () => openAddress(context, a.url))),
            Buttons([
              if (!a.yes) BusyButton("I'm interested", look: ButtonLook.filled, onPressed: () => interested(a, true, reload)),
              BusyButton(a.yes ? 'No longer interested' : 'Not for me', onPressed: () => interested(a, false, reload)),
            ]),
            ReportContent('missingpiece:ask', a.id, 'this message'),
          ]),
          if (sent.isNotEmpty) const SectionTitle('People you asked'),
          for (final a in sent) Panel(title: a.title, children: [
            Quiet('You asked ${countOf(a.asked, 'person', 'people')}. '
              '${a.interested.isEmpty ? 'No answer yet.' : '${countOf(a.interested.length, 'person', 'people')} said yes.'}'),
            for (final p in a.interested) PersonRowTile(userId: p.userId, name: p.name, subtitle: p.status),
          ]),
          if (teams.isNotEmpty) const SectionTitle('Teams you started'),
          for (final t in teams) Panel(title: t.name, onTap: () => openGroupChat(context, t.groupId), children: [
            Quiet([if (t.title.isNotEmpty) 'For ${t.title}', 'started ${agoWords(t.createdAt)}'].join(' · ')),
            for (final p in t.people) PersonRowTile(userId: p.userId, name: p.name,
              subtitle: _teamAnswers[p.status] ?? 'Waiting'),
          ]),
          const Padding(padding: EdgeInsets.symmetric(horizontal: 16), child: WebNote(
            "Sharing a call and choosing a team for it is done on Agora's website.",
            path: '/opportunities', action: 'Open calls on the web')),
        ]);
      });
  }
}

class _Pings extends StatelessWidget {
  const _Pings();

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).features.missingPiece;
    return AgoraLoader<PingSettings>(load: api.settings, builder: (context, s, reload) => ListView(
      physics: const AlwaysScrollableScrollPhysics(), padding: const EdgeInsets.only(bottom: 96), children: [
        SwitchListTile(key: const Key('piece-pings'), value: s.on, title: const Text('Ask me when my skills could help'),
          subtitle: const Text('We compare requests with your profile and papers. Off: nobody can ask you here, '
            'and no one is told.'),
          onChanged: (on) async {
            if (await act(context, () => api.setPings(on),
                done: on ? 'You can be asked again.' : 'We will not ask you.')) {
              await reload();
            }
          }),
        ListTile(title: Text('At most ${countOf(s.weeklyLimit, 'question', 'questions')} a week, whoever asks'),
          subtitle: Text('This week: ${s.askedThisWeek}')),
        const HelpText('People you blocked or muted cannot reach you here, and requests with your muted words are left '
          'out. AI agents cannot answer for you.'),
      ]));
  }
}
