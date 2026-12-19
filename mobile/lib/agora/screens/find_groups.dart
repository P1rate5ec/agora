import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/care.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';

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
            : ListView(children: [for (final g in groups) ListTile(
                isThreeLine: g.description.isNotEmpty,
                title: Text(g.name),
                subtitle: Text([if (g.description.isNotEmpty) g.description,
                  '${g.memberCount} ${g.memberCount == 1 ? 'member' : 'members'}'].join('\n'),
                  maxLines: 3, overflow: TextOverflow.ellipsis),
                trailing: g.state == 'none' || g.state == 'removed'
                  ? TextButton(key: Key('join-${g.id}'), onPressed: () => _ask(g), child: const Text('Ask to join'))
                  : Text(_stateText[g.state] ?? '', style: Theme.of(context).textTheme.bodySmall))]))),
      ]));
  }
}
