import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../api/group_admin.dart' show GroupStanding;
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'find_groups.dart';
import 'group_detail.dart';
import 'group_links.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/errors.dart';

export 'group_assistant.dart' show GroupAssistantScreen;
export 'group_detail.dart' show GroupDetailScreen;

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
        IconButton(key: const Key('join-by-link'), tooltip: 'Join with a link', icon: const Icon(Icons.add_link_rounded),
          onPressed: () async {
            await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const JoinByLinkScreen()));
            if (mounted) setState(() => _version++);
          }),
      ]),
      floatingActionButton: FloatingActionButton.extended(key: const Key('new-group'),
        icon: const Icon(Icons.add_rounded), label: const Text('New group'),
        onPressed: () async {
          final made = await Navigator.of(context).push(MaterialPageRoute<bool>(
            builder: (_) => const NewGroupScreen()));
          if (made == true && mounted) setState(() => _version++);
        }),
      body: AgoraLoader<(List<AgoraGroup>, List<GroupInvite>, List<GroupStanding>)>(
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
          List<GroupStanding> standing = const [];
          try {
            standing = [for (final g in await api.groupAdmin.standing())
              if (const {'pending', 'removed', 'banned'}.contains(g.state)) g];
          } on Exception {
            standing = const [];
          }
          return (groups, invites, standing);
        },
        builder: (context, data, reload) => data.$1.isEmpty && data.$2.isEmpty && data.$3.isEmpty
          ? emptyList('You are not in a group yet. Find a public group with the search button, or accept an invite.')
          : ListView(padding: const EdgeInsets.only(bottom: 88), children: [
            for (final i in data.$2) GroupInviteTile(invite: i, onChanged: reload),
            for (final g in data.$1) ListTile(
              title: Text(g.name),
              subtitle: Text(['${g.memberCount} ${g.memberCount == 1 ? 'member' : 'members'}',
                if (g.isAdmin) 'you are an admin'].join(' · ')),
              trailing: const Icon(Icons.chevron_right),
              // Leaving, archiving or renaming happens on the group's page.
              onTap: () async {
                await Navigator.of(context).push(MaterialPageRoute<void>(
                  builder: (_) => GroupDetailScreen(groupId: g.id)));
                await reload();
              }),
            if (data.$3.isNotEmpty) const SectionTitle('Your requests and past groups'),
            for (final g in data.$3) ListTile(title: Text(g.groupName),
              subtitle: Text(membershipHelp[g.state] ?? '')),
          ])));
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
    return ActionRow(below: true,
      leading: const AgoraGlyph('group'),
      title: Text('Invitation to ${invite.groupName}'),
      actions: [
        TextButton(key: Key('invite-decline-${invite.id}'),
          onPressed: () => _answer(context, api.declineGroupInvite, 'decline'), child: const Text('Decline')),
        FilledButton(key: Key('invite-accept-${invite.id}'),
          onPressed: () => _answer(context, api.acceptGroupInvite, 'join'), child: const Text('Join')),
      ]);
  }
}
