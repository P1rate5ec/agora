import 'package:material_ui/material_ui.dart';

import '../screens/group_detail.dart' show GroupDetailScreen;
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'feature_forms.dart';
import 'feature_parts.dart';
import 'paper_rooms_api.dart';

const _noSummary = {'off': 'No AI summary was asked for.',
  'no_abstract': 'This paper has no public abstract, so there is nothing to summarise.',
  'unavailable': 'The AI summary is not available right now.'};

/// Who may come in: only people the host adds, or the host's connections by themselves.
class RoomAudience extends StatelessWidget {
  const RoomAudience({super.key, required this.network, required this.onChanged});

  final bool network;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) => RadioGroup<bool>(groupValue: network,
    onChanged: (v) { if (v != null && v != network) onChanged(v); }, child: const Column(children: [
      RadioListTile<bool>(value: false, contentPadding: EdgeInsets.zero, title: Text('People I add'),
        subtitle: Text('Only people you add can come in.')),
      RadioListTile<bool>(value: true, contentPadding: EdgeInsets.zero, title: Text('My connections'),
        subtitle: Text('Your connections can find the room and join by themselves.')),
    ]));
}

/// One paper room, or its door when the member is not inside.
class PaperRoomScreen extends StatelessWidget {
  const PaperRoomScreen({super.key, required this.roomId});

  final String roomId;

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).features.paperRooms;
    return Scaffold(appBar: AppBar(title: const Text('Paper room')), body: AgoraLoader<(PaperRoom?, RoomDoor?)>(
      load: () => api.room(roomId),
      missing: 'This room is not open to you. It may be private, or no longer exist. Its host can add you.',
      builder: (context, data, reload) => ListView(physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.symmetric(vertical: 8), children: switch (data) {
          (final PaperRoom r, _) => _inside(context, api, r, reload),
          (_, final RoomDoor d) => [Panel(title: d.title, children: [
            Quiet(byline(d.authors, d.year)),
            PersonRowTile(userId: d.hostId, name: d.hostName,
              subtitle: 'Opened this room. ${d.people == 1 ? '1 person is' : '${d.people} people are'} inside.'),
            const Quiet('Everyone in the room will see that you joined, and you will share a group chat with them.'),
            Buttons([BusyButton('Join the room', busyLabel: 'Joining…', look: ButtonLook.filled, onPressed: () async {
              if (await act(context, () => api.join(d.id), done: 'You are in.')) await reload();
            })]),
          ])],
          _ => const [],
        })));
  }

  List<Widget> _inside(BuildContext context, PaperRoomsApi api, PaperRoom r, Future<void> Function() reload) {
    final p = r.paper;
    final others = r.members.any((m) => !m.isMe && !m.isAgent);
    return [
      if (r.archived) const Padding(padding: EdgeInsets.symmetric(horizontal: 12),
        child: Notice('This room is archived. You can read it, but nothing can change.')),
      Panel(title: p.title, children: [
        Quiet(byline(p.authors, p.year)),
        if (p.details == 'member') const Quiet('These details were typed in by a member. We could not check them.'),
        if (p.details == 'none') const Quiet('We could not find anything about this paper yet.'),
        Buttons([
          FilledButton.icon(icon: const Icon(Icons.chat_bubble_outline), label: const Text('Open the chat'),
            onPressed: () => openGroupChat(context, r.groupId)),
          if (p.url.isNotEmpty) OutlinedButton(onPressed: () => openAddress(context, p.url), child: const Text('Read the paper')),
          for (final l in r.links) OutlinedButton(onPressed: () => openAddress(context, l.url),
            child: Text('${l.kind == 'code' ? 'Code' : 'Data'}: ${_host(l.url)}')),
        ]),
        if (p.abstract.isNotEmpty) ExpansionTile(tilePadding: EdgeInsets.zero, title: const Text('Abstract'),
          expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
          initiallyExpanded: p.abstract.length < 900, children: [ReadText(p.abstract)]),
      ]),
      _Summary(room: r, reload: reload),
      Panel(title: 'People (${r.members.length})', children: [
        for (final m in r.members) PersonRowTile(userId: m.userId, name: m.isMe ? 'You' : m.name, link: m.linkable && !m.isMe,
          isAgent: m.isAgent, subtitle: [if (m.isAgent) 'AI, not a person', if (m.host) 'Host'].join(' · ')),
        if (r.isHost && !r.archived) Buttons([OutlinedButton(child: const Text('Add people'), onPressed: () async {
          await openScreen<void>(context, GroupDetailScreen(groupId: r.groupId));
          if (context.mounted) await reload();
        })]),
      ]),
      if (r.isHost && !r.archived) Panel(title: 'Who can join', children: [
        RoomAudience(network: r.network, onChanged: (v) async {
          if (await act(context, () => api.setAudience(r.id, network: v), done: 'Saved.')) await reload();
        })]),
      Padding(padding: const EdgeInsets.symmetric(horizontal: 12),
        child: ReportContent('paperrooms:room', r.id, 'this room and its summary')),
      Padding(padding: const EdgeInsets.symmetric(horizontal: 12), child: Align(
        alignment: AlignmentDirectional.centerStart, child: TextButton(child: const Text('Leave the room'),
          onPressed: () async {
            final left = await confirmAndRun(context, title: 'Leave this room?', action: 'Leave', danger: true,
              body: !others ? 'Nobody else is in the room.' : r.isHost ? 'Someone else becomes the host.' : null,
              run: () => api.leave(r.id));
            if (left && context.mounted) Navigator.pop(context);
          }))),
    ];
  }
}

String _host(String url) => (Uri.tryParse(url)?.host ?? '').replaceFirst(RegExp(r'^www\.'), '');

/// A member's own words come first, then the labelled AI text, which each reader can hide.
class _Summary extends StatelessWidget {
  const _Summary({required this.room, required this.reload});

  final PaperRoom room;
  final Future<void> Function() reload;

  @override
  Widget build(BuildContext context) {
    final r = room;
    final api = AgoraScope.of(context).features.paperRooms;
    final own = r.ownSummary.isNotEmpty;
    final mayWrite = !r.archived && (!own || r.ownIsMine || r.isHost);
    Future<void> go(Future<void> Function() run, [String? done]) async {
      if (await act(context, run, done: done)) await reload();
    }
    return Panel(title: 'Summary', children: [
      if (own) ...[Words(r.ownSummary), Quiet(r.ownIsMine ? 'Written by you' : 'Written by ${r.ownBy}')],
      if (r.summary.isEmpty) ...[if (!own) Quiet(_noSummary[r.summaryState] ?? 'No summary yet.')]
      else if (r.summaryHidden) const Quiet('You hid the AI summary.')
      else AiWords(r.summary, note: 'Written from the abstract. Check it against the paper.'),
      Buttons([
        if (mayWrite) OutlinedButton(child: Text(own ? 'Edit' : 'Write a summary'), onPressed: () async {
          final saved = await writeText(context, title: 'Your summary', label: 'Summary', action: 'Save', maxLength: 3000,
            helper: 'Shown to everyone in the room, with your name.', initial: r.ownSummary, required: true,
            run: (text) => api.writeSummary(r.id, text));
          if (!saved || !context.mounted) return;
          showAgoraSnack(context, 'Saved. Everyone in the room sees it.');
          await reload();
        }),
        if (own && mayWrite) TextButton(child: const Text('Remove'), onPressed: () async {
          if (await confirmAndRun(context, title: 'Remove this summary for everyone?', action: 'Remove', danger: true,
              run: () => api.writeSummary(r.id, ''))) {
            await reload();
          }
        }),
        if (!r.archived && r.summary.isEmpty && r.paper.abstract.isNotEmpty && r.paper.details != 'member')
          BusyButton('Ask AI for a summary', busyLabel: 'Working…', onPressed: () => go(() => api.askAiSummary(r.id))),
        if (r.summary.isNotEmpty) BusyButton(r.summaryHidden ? 'Show the AI summary' : 'Hide the AI summary',
          look: ButtonLook.text, onPressed: () => go(() => api.hideSummary(r.id, !r.summaryHidden))),
      ]),
      if (r.questions.isNotEmpty) ...[
        const SizedBox(height: 12),
        Text('Questions to start with', style: Theme.of(context).textTheme.titleSmall),
        if (r.questionsAreAi) const Tags([Tag('AI', strong: true)]),
        for (final q in r.questions) Words('• $q'),
      ],
    ]);
  }
}
