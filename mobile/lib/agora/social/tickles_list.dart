/// Tickles: the list of hypothetical questions a member can see, and starting one in a group.
library;

import 'package:material_ui/material_ui.dart';

import '../widgets/empty_note.dart';
import '../api/agora_models.dart' show AgoraGroup;
import '../features/launch_features.dart';
import '../services.dart';
import '../widgets/loader.dart';
import 'api/tickles_api.dart';
import 'tickle_detail.dart';
import 'widgets.dart';

TicklesApi ticklesApi(BuildContext context) => TicklesApi(AgoraScope.of(context).agora.http);

class TicklesScreen extends StatefulWidget {
  const TicklesScreen({super.key});

  @override
  State<TicklesScreen> createState() => _TicklesScreenState();
}

class _TicklesScreenState extends State<TicklesScreen> {
  int _version = 0;

  @override
  Widget build(BuildContext context) => ModuleGate(feature: Feature.tickles, title: 'Tickles', child: Builder(
    builder: (context) => Scaffold(
      appBar: AppBar(title: const Text('Tickles')),
      floatingActionButton: FloatingActionButton.extended(icon: const Icon(Icons.add), label: const Text('New tickle'),
        onPressed: () async {
          await push(context, const NewTickleScreen());
          if (mounted) setState(() => _version++);
        }),
      body: LoadList<List<Tickle>>(key: ValueKey(_version), load: ticklesApi(context).list,
        builder: (context, items, reload) => [
          const Muted('"What if" questions your groups play with. The group votes on what joins the canon: '
            'shared fiction, not statements of fact.'),
          if (items.isEmpty) const EmptyNote(glyph: 'imagine', title: 'No tickles yet',
            text: 'Start one in a group you belong to.'),
          for (final t in items) OpenRow(title: t.title,
            lines: [if (t.premise.isNotEmpty) t.premise.length > 120 ? '${t.premise.substring(0, 120)}…' : t.premise],
            tags: [Tag(t.kindLabel), Tag(t.visibility == 'public' ? 'Public' : 'Group only'),
              if (t.archived) const Tag('Archived')],
            onTap: () async {
              await push(context, TickleScreen(tickleId: t.id));
              await reload();
            }),
        ]))));
}

class NewTickleScreen extends StatelessWidget {
  const NewTickleScreen({super.key});

  @override
  Widget build(BuildContext context) => ModuleGate(feature: Feature.tickles, title: 'New tickle', child: Builder(
    builder: (context) => Scaffold(appBar: AppBar(title: const Text('New tickle')),
      body: AgoraLoader<List<AgoraGroup>>(load: AgoraScope.of(context).agora.myGroups,
        builder: (context, groups, _) => groups.isEmpty
          ? emptyList('A tickle belongs to a group. Join or start a group first.')
          : _Form(groups)))));
}

class _Form extends StatefulWidget {
  const _Form(this.groups);

  final List<AgoraGroup> groups;

  @override
  State<_Form> createState() => _FormState();
}

class _FormState extends State<_Form> with Busy<_Form> {
  late String _group = widget.groups.first.id;
  String _kind = 'hypothetical', _visibility = 'private';
  final _title = TextEditingController(), _premise = TextEditingController();

  @override
  void dispose() {
    _title.dispose();
    _premise.dispose();
    super.dispose();
  }

  Future<void> _create() async {
    Tickle? made;
    final ok = await act(() async => made = await ticklesApi(context).create(groupId: _group,
      title: _title.text.trim(), premise: _premise.text.trim(), kind: _kind, visibility: _visibility),
      doing: 'start the tickle');
    if (ok && mounted) {
      await Navigator.of(context).pushReplacement(
        MaterialPageRoute<void>(builder: (_) => TickleScreen(tickleId: made!.id)));
    }
  }

  @override
  Widget build(BuildContext context) => Body([
    Choice<String>(label: 'Group', value: _group, options: {for (final g in widget.groups) g.id: g.name},
      onChanged: (v) => _group = v ?? _group),
    field(_title, 'Title', max: 200, key: const Key('tickle-title'), onChanged: (_) => setState(() {})),
    field(_premise, 'Premise (what if…?)', lines: 3, max: 5000),
    Choice<String>(label: 'Kind', value: _kind, options: tickleKinds, onChanged: (v) => _kind = v ?? _kind),
    Choice<String>(label: 'Who can see it', value: _visibility,
      options: const {'private': 'Group members only', 'public': 'Anyone signed in (members vote)'},
      onChanged: (v) => _visibility = v ?? _visibility),
    Buttons([FilledButton(onPressed: busy || _title.text.trim().length < 3 ? null : _create,
      child: const Text('Start tickle'))]),
  ]);
}
