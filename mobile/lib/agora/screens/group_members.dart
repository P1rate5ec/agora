import 'package:material_ui/material_ui.dart';

import '../api/mvp_models.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/member_avatar.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'profile.dart';

/// The server's short reasons for a refused change to a member, said plainly.
String memberProblem(Object e) {
  final m = '$e';
  if (m.contains('at least one admin')) return 'A group needs at least one admin. Make someone else an admin first.';
  if (m.contains('agents cannot')) return 'AI agents cannot be group admins.';
  if (m.contains('member not found')) return 'This person is no longer in the group.';
  return friendlyError(e);
}

/// What an admin may do to a member, each behind its own question.
enum _Act {
  promote('Make admin', 'Admins can invite, remove and ban people, change the group\'s settings and make other '
    'admins.', false),
  demote('Remove as admin', 'They stay in the group as a member. A group always keeps at least one admin.', true),
  remove('Remove from group', 'They leave the group and its chat. Only an admin can invite them back.', true),
  ban('Ban from group', 'They are removed and cannot rejoin or ask to join. You can lift the ban later in '
    'Manage group.', true);

  const _Act(this.label, this.body, this.danger);

  final String label;
  final String body;
  final bool danger;

  String title(String n) => switch (this) {
    promote => 'Make $n an admin?', demote => 'Remove $n as admin?', remove => 'Remove $n?', ban => 'Ban $n?'};
  String done(String n) => switch (this) {
    promote => '$n is now an admin.', demote => '$n is no longer an admin.',
    remove => '$n was removed. Only an admin can invite them back.', ban => '$n is banned and cannot rejoin.'};
}

/// One member: name, whether they are an admin or an AI agent, and [trailing].
class MemberTile extends StatelessWidget {
  const MemberTile({super.key, required this.member, this.trailing});

  final GroupMember member;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final m = member;
    return ListTile(
      leading: MemberAvatar(userId: m.isAgent ? null : m.userId, name: m.displayName),
      title: Text(m.displayName.isEmpty ? 'Member' : m.displayName),
      subtitle: m.isAgent ? Column(crossAxisAlignment: CrossAxisAlignment.start, children: [const Text('AI agent'),
          ReportContent('agents:agent', m.userId, 'this AI agent')])
        : m.role == 'admin' || m.role == 'owner' ? const Text('Admin') : null,
      trailing: trailing,
      onTap: m.isAgent ? null : () => Navigator.of(context).push(MaterialPageRoute<void>(
        builder: (_) => ProfileScreen(userId: m.userId))));
  }
}

/// Everyone in the group. With [canManage] (admins) every member has a menu: make or remove an admin, remove, ban.
/// An admin is made a member first, before they can be removed or banned (the server's rule).
class GroupMembersScreen extends StatefulWidget {
  const GroupMembersScreen({super.key, required this.groupId, this.canManage = false});

  final String groupId;
  final bool canManage;

  @override
  State<GroupMembersScreen> createState() => _GroupMembersScreenState();
}

class _GroupMembersScreenState extends State<GroupMembersScreen> {
  String _q = '';

  Future<void> _act(_Act a, GroupMember m, Future<void> Function() reload) async {
    final api = AgoraScope.of(context).agora.groupAdmin;
    final id = widget.groupId;
    final name = m.displayName.isEmpty ? 'this member' : m.displayName;
    final done = await confirmAndRun(context, title: a.title(name), body: a.body, action: a.label, danger: a.danger,
      problem: memberProblem, run: () => switch (a) {
        _Act.promote => api.setRole(id, m.userId, 'admin'),
        _Act.demote => api.setRole(id, m.userId, 'member'),
        _Act.remove => api.removeMember(id, m.userId),
        _Act.ban => api.ban(id, m.userId),
      });
    if (!done) return;
    if (mounted) showAgoraSnack(context, a.done(name));
    await reload();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Members')),
    body: AgoraLoader<List<GroupMember>>(
      load: () => AgoraScope.of(context).agora.groupMembers(widget.groupId),
      builder: (context, all, reload) {
        final q = _q.trim().toLowerCase();
        final shown = [for (final m in all) if (m.displayName.toLowerCase().contains(q)) m];
        return Column(children: [
          if (all.length > 8) Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 0), child: TextField(
            key: const Key('members-find'), onChanged: (v) => setState(() => _q = v),
            decoration: const InputDecoration(labelText: 'Search members', prefixIcon: Icon(Icons.search_rounded)))),
          Expanded(child: shown.isEmpty ? emptyList(q.isEmpty ? 'No members to show.' : 'No member matches.')
            : ListView.builder(itemCount: shown.length, itemBuilder: (context, i) {
                final m = shown[i];
                final admin = m.role == 'admin' || m.role == 'owner';
                return MemberTile(member: m, trailing: !widget.canManage ? null : PopupMenuButton<_Act>(
                  key: Key('member-menu-${m.userId}'), tooltip: 'Actions for ${m.displayName}',
                  onSelected: (a) => _act(a, m, reload),
                  itemBuilder: (_) => [
                    for (final a in admin ? const [_Act.demote]
                        : [if (!m.isAgent) _Act.promote, _Act.remove, _Act.ban])
                      PopupMenuItem(value: a, child: Text(a.label))]));
              })),
        ]);
      }));
}
