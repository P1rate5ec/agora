import 'package:material_ui/material_ui.dart';

import '../../api/agora_models.dart';
import '../../api/mvp_models.dart';
import '../../services.dart';
import '../../widgets/agora_glyph.dart';
import '../private/common.dart';
import 'client.dart';
import 'documents.dart';
import 'interview.dart';
import 'offers.dart';
import 'projects.dart';

/// Unfinished Business: my handovers, and the ways to documents, stalled projects and offers.
class HandoverScreen extends StatelessWidget {
  const HandoverScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    final ho = HandoverClient(api.http);
    return LoadedPage<(List<HandoverSummary>, List<AgoraGroup>)>(
      module: 'handover', title: 'Unfinished Business',
      load: () async {
        final (mine, groups) = await (ho.mine(), api.myGroups()).wait;
        return (mine, groups);
      },
      builder: (context, data, reload) {
        final (mine, groups) = data;
        ListTile way(String glyph, String title, String text, Widget screen) => ListTile(
          contentPadding: EdgeInsets.zero, leading: AgoraGlyph(glyph), title: Text(title), subtitle: Text(text),
          onTap: () => push(context, screen, reload));
        return [
          const Para('Hand work on properly, and find someone to finish what stalled, with credit agreed up front.'),
          Section(title: 'My handovers', children: [
            if (mine.isEmpty) const Para('You have no handovers.'),
            for (final h in mine) ListTile(contentPadding: EdgeInsets.zero, title: Text(h.groupName),
              subtitle: Text(h.statusLine), onTap: () => push(context, HandoverInterviewScreen(id: h.id), reload)),
          ]),
          _Start(groups: groups, ho: ho, reload: reload),
          Section(title: 'Groups and projects', children: [
            way('storehouse', 'Filed handovers', 'What former members left behind', const HandoverDocumentsScreen()),
            way('tool', 'Stalled projects', 'List work that needs someone to finish it', const HandoverProjectsScreen()),
            way('aid', 'Offers and open board', 'Work you could finish', const HandoverOffersScreen()),
          ]),
        ];
      });
  }
}

class _Start extends StatefulWidget {
  const _Start({required this.groups, required this.ho, required this.reload});

  final List<AgoraGroup> groups;
  final HandoverClient ho;
  final Future<void> Function() reload;

  @override
  State<_Start> createState() => _StartState();
}

class _StartState extends State<_Start> with Busy {
  String? _group;
  String _who = '';
  String? _asked;
  List<GroupMember> _people = const [];

  Future<void> _pick(String? id) async {
    setState(() { _group = id; _who = ''; _asked = null; _people = const []; problem = null; });
    final group = widget.groups.where((g) => g.id == id).firstOrNull;
    if (group?.myRole != 'admin') return;
    try {
      final members = await AgoraScope.of(context).agora.groupMembers(group!.id);
      if (mounted && _group == id) {
        setState(() => _people = [for (final m in members) if (m.role != 'admin' && !m.isAgent) m]);
      }
    } catch (e) {
      if (mounted) setState(() => problem = serverWords(e));
    }
  }

  Future<void> _go() async {
    final group = _group!;
    Handover? started;
    String? asked;
    final done = await run(() async {
      if (_who.isEmpty) {
        started = await widget.ho.start(group);
      } else {
        asked = await widget.ho.ask(group, _who);
      }
    });
    if (!done || !mounted) return;
    if (started != null) {
      await push(context, HandoverInterviewScreen(id: started!.id), widget.reload);
    } else {
      setState(() { _asked = asked; _who = ''; });
      await widget.reload();
    }
  }

  @override
  Widget build(BuildContext context) => Section(title: 'Start a handover', children: [
    const Hint('A few questions, one at a time. You can stop and come back. Nothing is shared until you file the document.'),
    if (widget.groups.isEmpty) const Para('Join a group first: a handover is written for a group.')
    else ...[
      RadioGroup<String>(groupValue: _group, onChanged: _pick, child: Column(children: [
        for (final g in widget.groups) RadioListTile<String>(contentPadding: EdgeInsets.zero, value: g.id,
          title: Text(g.name)),
      ])),
      if (_people.isNotEmpty) ...[
        Semantics(header: true, child: const Text('Who is writing it')),
        RadioGroup<String>(groupValue: _who, onChanged: (v) => setState(() => _who = v ?? ''),
          child: Column(children: [
            const RadioListTile<String>(contentPadding: EdgeInsets.zero, value: '', title: Text('Me')),
            for (final m in _people) RadioListTile<String>(contentPadding: EdgeInsets.zero, value: m.userId,
              title: Text(m.displayName.isEmpty ? 'Member' : m.displayName)),
          ])),
      ],
      if (_asked != null) Semantics(liveRegion: true,
        child: Para('Asked $_asked. Their answers stay private until they file the document.')),
      Buttons([FilledButton(onPressed: _group == null || busy ? null : _go,
        child: Text(_who.isEmpty ? 'Start my handover' : 'Ask for a handover'))]),
    ],
    Problem(problem),
  ]);
}
