import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/care.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';

const _stateText = {'member': 'You are a member', 'requested': 'Request sent', 'pending': 'Request sent',
  'invited': 'You are invited: see Groups'};

/// Public groups (`GET /v1/groups/explore`) with "Ask to join". Private groups
/// never appear here; they are reached by invite.
class FindGroupsScreen extends StatefulWidget {
  const FindGroupsScreen({super.key, this.initialQuery = ''});

  final String initialQuery;

  @override
  State<FindGroupsScreen> createState() => _FindGroupsScreenState();
}

class _FindGroupsScreenState extends State<FindGroupsScreen> {
  late final _q = TextEditingController(text: widget.initialQuery);
  Timer? _debounce;
  int _version = 0;

  @override
  void dispose() {
    _debounce?.cancel();
    _q.dispose();
    super.dispose();
  }

  Future<void> _ask(GroupCard g) async {
    final note = TextEditingController();
    final ok = await showDialog<bool>(context: context, builder: (c) => AlertDialog(
      title: Text('Ask to join ${g.name}?'),
      content: TextField(key: const Key('join-note'), controller: note, maxLength: 500, maxLines: 3,
        decoration: const InputDecoration(labelText: 'Note to the admins (optional)')),
      actions: [
        TextButton(onPressed: () => Navigator.pop(c), child: const Text('Cancel')),
        FilledButton(key: const Key('join-send'), onPressed: () => Navigator.pop(c, true),
          child: const Text('Send request')),
      ]));
    if (ok != true || !mounted) return;
    try {
      await AgoraScope.of(context).agora.care.requestToJoin(g.id, note: note.text.trim());
      if (mounted) showAgoraSnack(context, 'Request sent. The admins will decide.');
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: 'send your request');
    }
    if (mounted) setState(() => _version++);
  }

  @override
  Widget build(BuildContext context) {
    final care = AgoraScope.of(context).agora.care;
    return Scaffold(
      appBar: AppBar(title: const Text('Find groups')),
      body: Column(children: [
        Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
          child: TextField(key: const Key('group-search'), controller: _q,
            decoration: const InputDecoration(hintText: 'Search public groups', prefixIcon: Icon(Icons.search_rounded)),
            onChanged: (_) {
              _debounce?.cancel();
              _debounce = Timer(const Duration(milliseconds: 350), () {
                if (mounted) setState(() => _version++);
              });
            })),
        Expanded(child: AgoraLoader<List<GroupCard>>(
          key: ValueKey(_version),
          load: () => care.exploreGroups(q: _q.text.trim()),
          builder: (context, groups, _) => groups.isEmpty
            ? emptyList(_q.text.trim().isEmpty ? 'No public groups yet. You can start one from Groups.'
                : 'No public group matches. Try other words.')
            : ListView(children: [for (final g in groups) ActionRow(below: true,
                title: Text(g.name),
                subtitle: Text([if (g.description.isNotEmpty) g.description,
                  '${g.memberCount} ${g.memberCount == 1 ? 'member' : 'members'}'].join('\n'),
                  maxLines: 3, overflow: TextOverflow.ellipsis),
                actions: [g.state == 'none' || g.state == 'removed'
                  ? TextButton(key: Key('join-${g.id}'), onPressed: () => _ask(g),
                      child: Text('Ask to join', semanticsLabel: 'Ask to join ${g.name}'))
                  : Text(_stateText[g.state] ?? '', style: Theme.of(context).textTheme.bodySmall),
                  ReportContent('groups:group', g.id, g.name, mine: g.state == 'member')])]))),
      ]));
  }
}

/// New group (`POST /v1/groups`): a name, what it is for, and whether it is
/// listed. AI stays off in a new group (the server's default); admins can
/// change that on the group's page.
class NewGroupScreen extends StatefulWidget {
  const NewGroupScreen({super.key});

  @override
  State<NewGroupScreen> createState() => _NewGroupScreenState();
}

class _NewGroupScreenState extends State<NewGroupScreen> {
  final _name = TextEditingController();
  final _about = TextEditingController();
  bool _public = false;
  bool _busy = false;
  String? _problem;

  @override
  void dispose() {
    _name.dispose();
    _about.dispose();
    super.dispose();
  }

  Future<void> _create() async {
    final name = _name.text.trim();
    setState(() => _problem = name.isEmpty ? 'Give the group a name.' : null);
    if (name.isEmpty) return;
    setState(() => _busy = true);
    try {
      await AgoraScope.of(context).agora.createGroup(name: name, description: _about.text.trim(), public: _public);
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: 'create the group');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('New group'), actions: [
      TextButton(key: const Key('group-create'), onPressed: _busy ? null : _create, child: const Text('Create'))]),
    body: ListView(padding: const EdgeInsets.all(16), children: [
      TextField(key: const Key('group-name'), controller: _name, maxLength: 200,
        decoration: InputDecoration(labelText: 'Name', errorText: _problem)),
      TextField(key: const Key('group-about'), controller: _about, maxLength: 2000, maxLines: 4,
        decoration: const InputDecoration(labelText: 'What is it for? (optional)')),
      SwitchListTile(key: const Key('group-public'), contentPadding: EdgeInsets.zero, value: _public,
        onChanged: (v) => setState(() => _public = v),
        title: const Text('List this group in Find groups'),
        subtitle: Text(_public ? 'Anyone on Agora can see its name and description and ask to join. You decide who gets in.'
          : 'Private: only people you invite can see it.')),
    ]));
}
