import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../api/mvp_models.dart';
import '../features/features_hub.dart' show askSecondOpinion;
import '../features/launch_features.dart';
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/safety_menu.dart';
import 'find_groups.dart';
import 'profile.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/errors.dart';

/// My groups (`GET /v1/groups`). Group chat itself happens in Chats (Zulip).
class GroupsScreen extends StatefulWidget {
  const GroupsScreen({super.key});

  @override
  State<GroupsScreen> createState() => _GroupsScreenState();
}

class _GroupsScreenState extends State<GroupsScreen> {
  /// Bumped after a group is created, to load the list again.
  int _version = 0;

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    return Scaffold(
      appBar: AppBar(title: const Text('Groups'), actions: [
        IconButton(key: const Key('find-groups'), tooltip: 'Find groups', icon: const AgoraGlyph('search'),
          onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(
            builder: (_) => const FindGroupsScreen()))),
      ]),
      floatingActionButton: FloatingActionButton.extended(key: const Key('new-group'),
        icon: const Icon(Icons.add_rounded), label: const Text('New group'),
        onPressed: () async {
          final made = await Navigator.of(context).push(MaterialPageRoute<bool>(
            builder: (_) => const NewGroupScreen()));
          if (made == true && mounted) setState(() => _version++);
        }),
      body: AgoraLoader<(List<AgoraGroup>, List<GroupInvite>)>(
        key: ValueKey(_version),
        load: () async {
          final groups = await api.myGroups();
          // Invites are a bonus row: a failure there must not hide the member's groups.
          List<GroupInvite> invites = const [];
          try {
            invites = [for (final i in await api.myGroupInvites()) GroupInvite.fromJson(i)];
          } on Exception {
            invites = const [];
          }
          return (groups, invites);
        },
        builder: (context, data, reload) => data.$1.isEmpty && data.$2.isEmpty
          ? emptyList('You are not in a group yet. Find a public group with the search button, or accept an invite.')
          : ListView(children: [
            for (final i in data.$2) GroupInviteTile(invite: i, onChanged: reload),
            for (final g in data.$1) ListTile(
              title: Text(g.name),
              subtitle: Text('${g.memberCount} members · ${groupAiPolicies[g.aiPolicy] ?? g.aiPolicy}'),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(
                builder: (_) => GroupDetailScreen(groupId: g.id))))])));
  }
}

/// A pending invite to a group (`GET /v1/groups/invites/mine`).
class GroupInvite {
  const GroupInvite({required this.id, this.groupName = 'a group'});

  factory GroupInvite.fromJson(Map<String, Object?> j) {
    final group = j['group'];
    final name = j['group_name'] ?? (group is Map ? group['name'] : null);
    return GroupInvite(id: '${j['id'] ?? ''}', groupName: name is String && name.isNotEmpty ? name : 'a group');
  }

  final String id;
  final String groupName;
}

class GroupInviteTile extends StatelessWidget {
  const GroupInviteTile({super.key, required this.invite, required this.onChanged});

  final GroupInvite invite;
  final Future<void> Function() onChanged;

  Future<void> _answer(BuildContext context, Future<void> Function(String) call, String doing) async {
    try {
      await call(invite.id);
    } catch (e) {
      if (context.mounted) showAgoraError(context, e, doing: doing);
    }
    await onChanged();
  }

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    return ListTile(
      leading: const AgoraGlyph('group'),
      title: Text('Invitation to ${invite.groupName}'),
      trailing: Row(mainAxisSize: MainAxisSize.min, children: [
        TextButton(key: Key('invite-decline-${invite.id}'),
          onPressed: () => _answer(context, api.declineGroupInvite, 'decline'), child: const Text('Decline')),
        FilledButton(key: Key('invite-accept-${invite.id}'),
          onPressed: () => _answer(context, api.acceptGroupInvite, 'join'), child: const Text('Join')),
      ]));
  }
}

/// Members, AI policy, bots, and the group assistant (ask / summarise).
class GroupDetailScreen extends StatelessWidget {
  const GroupDetailScreen({super.key, required this.groupId});

  final String groupId;

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    final botsOn = AgoraScope.of(context).launchFeatures.isOn(Feature.bots);
    return AgoraLoader<(AgoraGroup, List<GroupMember>, List<GroupBot>)>(
      load: () async {
        final g = await api.group(groupId);
        final members = await api.groupMembers(groupId);
        List<GroupBot> bots = const [];
        if (botsOn) {
          try {
            bots = await api.groupBots(groupId);
          } on Exception {
            bots = const [];
          }
        }
        return (g, members, bots);
      },
      builder: (context, data, reload) {
        final (g, members, bots) = data;
        final isAdmin = g.myRole == 'admin' || g.myRole == 'owner';
        // Non-core group tools appear only once the server enables them (launch_features.dart).
        final on = AgoraScope.of(context).launchFeatures;
        return Scaffold(
          appBar: AppBar(title: Text(g.name), actions: [
            SafetyMenu(name: 'group', onReport: () => reportContent(context, kind: 'group', targetId: g.id),
              onBlock: () => showAgoraSnack(context, 'To stop seeing a group, leave it.')),
          ]),
          body: ListView(children: [
            if (g.description.isNotEmpty) Padding(padding: const EdgeInsets.all(16),
              child: Text(g.description)),
            if (g.sizeNote != null) ListTile(leading: const AgoraGlyph('group'), title: Text(g.sizeNote!)),
            ListTile(
              leading: const AgoraGlyph('rule'),
              title: const Text('AI policy'),
              subtitle: Text(groupAiPolicies[g.aiPolicy] ?? g.aiPolicy),
              trailing: isAdmin ? const Icon(Icons.edit_outlined) : null,
              onTap: !isAdmin ? null : () async {
                final p = await showDialog<String>(context: context, builder: (c) => SimpleDialog(
                  title: const Text('AI policy'),
                  children: [for (final e in groupAiPolicies.entries) SimpleDialogOption(
                    onPressed: () => Navigator.pop(c, e.key), child: Text(e.value))]));
                if (p == null || !context.mounted) return;
                try {
                  await api.setGroupAiPolicy(g.id, p);
                } catch (e) {
                  if (context.mounted) showAgoraError(context, e);
                }
                await reload();
              }),
            if (on.isOn(Feature.agents)) ListTile(
              leading: const AgoraGlyph('help'),
              title: const Text('Group assistant'),
              subtitle: const Text('Ask a question or get a summary. Answers are labelled AI.'),
              enabled: g.aiPolicy != 'humans_only',
              onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(
                builder: (_) => GroupAssistantScreen(groupId: g.id, groupName: g.name)))),
            if (on.isOn(Feature.secondOpinion)) ListTile(
              leading: const AgoraGlyph('diagnose'),
              title: const Text('Second Opinion'),
              subtitle: const Text('Ask a teammate, then an expert, to check something'),
              onTap: () => askSecondOpinion(context, contextKind: 'group', groupId: g.id)),
            const Divider(),
            Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
              child: Text('Members (${members.length})', style: Theme.of(context).textTheme.titleSmall)),
            for (final m in members) ListTile(
              title: Text(m.displayName.isEmpty ? m.userId : m.displayName),
              subtitle: Text(m.role),
              trailing: m.isAgent ? const Chip(label: Text('AI agent')) : null,
              onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(
                builder: (_) => ProfileScreen(userId: m.userId)))),
            if (on.isOn(Feature.bots)) ...[
            const Divider(),
            Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
              child: Text('Bots (${bots.length})', style: Theme.of(context).textTheme.titleSmall)),
            for (final b in bots) ListTile(
              leading: const AgoraGlyph('machine'),
              title: Text(b.name),
              subtitle: Text([b.label, if (b.commands.isNotEmpty) b.commands.join(', ')].join('\n')),
              isThreeLine: b.commands.isNotEmpty,
              trailing: TextButton(
                onPressed: () async {
                  try {
                    await api.openBotDm(b.id);
                    if (context.mounted) showAgoraSnack(context, 'Conversation with ${b.name} is open in Chats.');
                  } catch (e) {
                    if (context.mounted) showAgoraError(context, e);
                  }
                },
                child: Text('Message', semanticsLabel: 'Message ${b.name}'))),
            if (bots.isEmpty) const ListTile(title: Text('No bots installed. Admins add bots on the web.')),
            ],
            const Divider(),
            ListTile(leading: const AgoraGlyph('withdraw'), title: const Text('Leave group'),
              onTap: () async {
                try {
                  await api.leaveGroup(g.id);
                  if (context.mounted) Navigator.pop(context);
                } catch (e) {
                  if (context.mounted) showAgoraError(context, e);
                }
              }),
          ]));
      });
  }
}

class GroupAssistantScreen extends StatefulWidget {
  const GroupAssistantScreen({super.key, required this.groupId, required this.groupName});

  final String groupId;
  final String groupName;

  @override
  State<GroupAssistantScreen> createState() => _GroupAssistantScreenState();
}

class _GroupAssistantScreenState extends State<GroupAssistantScreen> {
  final _q = TextEditingController();
  final List<(String, AssistantAnswer?)> _log = [];
  bool _busy = false;
  bool _post = false;

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  Future<void> _run(Future<AssistantAnswer> Function() call, String asked) async {
    setState(() { _busy = true; _log.add((asked, null)); });
    try {
      final a = await call();
      setState(() => _log[_log.length - 1] = (asked, a));
    } catch (e) {
      setState(() => _log[_log.length - 1] =
        (asked, AssistantAnswer(answer: friendlyError(e), label: 'error')));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    return Scaffold(
      appBar: AppBar(title: Text('Assistant · ${widget.groupName}')),
      body: Column(children: [
        Expanded(child: ListView(padding: const EdgeInsets.all(16), children: [
          for (final (q, a) in _log) ...[
            Align(alignment: Alignment.centerRight, child: Card(child: Padding(
              padding: const EdgeInsets.all(12), child: Text(q)))),
            if (a == null) const LinearProgressIndicator()
            else Card(color: Theme.of(context).colorScheme.secondaryContainer, child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(a.label, key: const Key('ai-label'),
                  style: Theme.of(context).textTheme.labelSmall),
                Text(a.answer),
              ]))),
          ],
        ])),
        SwitchListTile(value: _post, onChanged: (v) => setState(() => _post = v),
          title: const Text('Post the answer to the group chat')),
        Padding(padding: const EdgeInsets.fromLTRB(8, 0, 8, 8), child: Row(children: [
          Expanded(child: TextField(controller: _q, maxLength: 4000,
            decoration: const InputDecoration(hintText: 'Ask the group assistant'))),
          IconButton(tooltip: 'Summarise', icon: const Icon(Icons.summarize_outlined),
            onPressed: _busy ? null : () => _run(() => api.summariseGroup(widget.groupId), 'Summarise')),
          IconButton(tooltip: 'Ask', icon: const Icon(Icons.send),
            onPressed: _busy ? null : () {
              final t = _q.text.trim();
              if (t.isEmpty) return;
              _q.clear();
              _run(() => api.askGroupAssistant(widget.groupId, t, post: _post), t);
            }),
        ])),
      ]));
  }
}
