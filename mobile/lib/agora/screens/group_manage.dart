import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../api/group_admin.dart';
import '../api/mvp_models.dart';
import '../features/launch_features.dart';
import '../services.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'group_limit.dart';
import 'group_links.dart';
import 'group_members.dart';
import 'group_recognition.dart';
import 'group_requests.dart';

/// Manage group (admins): members, join requests, invitations, links, bans, the group's name and visibility, AI
/// policy (only while AI agents are on) and closing it for good. The server checks the role on every call.
///
/// Pops with true when the group was archived, so the page under it closes too.
class ManageGroupScreen extends StatelessWidget {
  const ManageGroupScreen({super.key, required this.groupId});

  final String groupId;

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    return Scaffold(
      appBar: AppBar(title: const Text('Manage group')),
      body: AgoraLoader<(AgoraGroup, int?)>(
        load: () async {
          final g = await api.group(groupId);
          int? waiting;
          try {
            waiting = (await api.groupAdmin.joinRequests(groupId)).length;
          } catch (_) {
            waiting = null; // the row still opens the list, which says what went wrong
          }
          return (g, waiting);
        },
        builder: (context, d, reload) {
          final (g, waiting) = d;
          if (!g.isAdmin) return emptyList('Only admins of this group can manage it.');
          Future<void> go(Widget w) async {
            await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => w));
            await reload();
          }
          ListTile row(String key, String glyph, String title, String? help, VoidCallback onTap, {bool danger = false}) {
            final colour = danger ? Theme.of(context).colorScheme.error : null;
            return ListTile(key: Key('manage-$key'), leading: AgoraGlyph(glyph), title: Text(title),
              subtitle: help == null ? null : Text(help), trailing: danger ? null : const Icon(Icons.chevron_right),
              textColor: colour, iconColor: colour, onTap: onTap);
          }
          final agentsOn = AgoraScope.of(context).launchFeatures.isOn(Feature.agents);
          return ListView(padding: const EdgeInsets.only(bottom: 32), children: [
            const SectionTitle('Members'),
            row('members', 'group', 'Members', '${g.memberCount} · make an admin, remove or ban someone',
              () => go(GroupMembersScreen(groupId: g.id, canManage: true))),
            row('requests', 'wait', 'Join requests', switch (waiting) {
              null => null, 0 => 'Nobody is waiting', 1 => '1 person is waiting', final n => '$n people are waiting'},
              () => go(JoinRequestsScreen(groupId: g.id))),
            row('invite', 'bond', 'Invite a connection', null, () => go(InviteConnectionScreen(groupId: g.id))),
            row('links', 'send', 'Invite links', null, () => go(InviteLinksScreen(groupId: g.id))),
            row('bans', 'block', 'Banned people', null, () => go(GroupBansScreen(groupId: g.id))),
            const SectionTitle('Settings'),
            row('details', 'write', 'Name and description', g.name, () => go(EditGroupScreen(group: g))),
            row('visibility', 'private', 'Who can find this group', g.isPublic ? 'Public' : 'Private',
              () => go(GroupVisibilityScreen(group: g))),
            if (g.maxMembers case final most?) row('limit', 'group', 'Member limit', 'Up to $most members',
              () => go(GroupLimitScreen(group: g))),
            row('recognition', 'honor', 'Reputation in this group', null, () => go(GroupRecognitionScreen(groupId: g.id))),
            if (agentsOn) row('ai', 'machine', 'AI policy', groupAiPolicies[g.aiPolicy] ?? g.aiPolicy,
              () => chooseAiPolicy(context, g, reload)),
            const SectionTitle('Danger zone'),
            row('archive', 'danger', 'Archive group', 'Close it for everyone', () async {
              final nav = Navigator.of(context);
              final messenger = ScaffoldMessenger.maybeOf(context);
              final done = await confirmAndRun(context, title: 'Archive ${g.name}?',
                body: 'The group closes for everyone: it leaves your lists, nobody can join and invite links stop '
                  'working. This cannot be undone here.', action: 'Archive group', cancel: 'Keep group', danger: true,
                run: () => api.groupAdmin.archive(g.id));
              if (!done) return;
              messenger?.showSnackBar(SnackBar(content: Text('${g.name} is archived')));
              if (nav.mounted) nav.pop(true);
            }, danger: true),
          ]);
        }));
  }
}

/// Picks the group's AI policy. "AI may read and post" asks once more: it is a separate opt-in (groups/router.py).
Future<void> chooseAiPolicy(BuildContext context, AgoraGroup g, Future<void> Function() reload) async {
  final api = AgoraScope.of(context).agora;
  final p = await showDialog<String>(context: context, builder: (c) => SimpleDialog(
    title: const Text('AI policy'),
    children: [for (final e in groupAiPolicies.entries) SimpleDialogOption(
      onPressed: () => Navigator.pop(c, e.key), child: Text(e.value))]));
  if (p == null || p == g.aiPolicy || !context.mounted) return;
  if (p == 'post') {
    await confirmAndRun(context, title: 'Let AI agents post here?',
      body: 'AI agents in this group can then write in its chat, always labelled as AI. You can change this back '
        'at any time.', action: 'Allow posting', run: () => api.setGroupAiPolicy(g.id, p));
  } else {
    try {
      await api.setGroupAiPolicy(g.id, p);
    } catch (e) {
      if (context.mounted) showAgoraError(context, e, doing: 'save');
    }
  }
  await reload();
}

/// Name and description (`PATCH /v1/groups/{id}`).
class EditGroupScreen extends StatefulWidget {
  const EditGroupScreen({super.key, required this.group});

  final AgoraGroup group;

  @override
  State<EditGroupScreen> createState() => _EditGroupScreenState();
}

class _EditGroupScreenState extends State<EditGroupScreen> {
  late final _name = TextEditingController(text: widget.group.name);
  late final _about = TextEditingController(text: widget.group.description);
  bool _busy = false;
  String? _nameProblem;
  String? _problem;

  @override
  void dispose() {
    _name.dispose();
    _about.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final name = _name.text.trim(), about = _about.text.trim();
    setState(() { _nameProblem = name.isEmpty ? 'Give the group a name.' : null; _problem = null; });
    if (name.isEmpty) return;
    setState(() => _busy = true);
    try {
      await AgoraScope.of(context).agora.groupAdmin.update(widget.group.id,
        name: name == widget.group.name ? null : name, description: about == widget.group.description ? null : about);
      if (mounted) Navigator.pop(context);
    } catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _problem = '$e'.contains('text not allowed')
            ? "This text can't be used. Remove anything that breaks the community rules and try again."
            : friendlyError(e);
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Name and description'), actions: [
      TextButton(key: const Key('group-save'), onPressed: _busy ? null : _save,
        child: Text(_busy ? 'Saving…' : 'Save'))]),
    body: ListView(padding: const EdgeInsets.all(16), children: [
      TextField(key: const Key('edit-group-name'), controller: _name, maxLength: 200,
        decoration: InputDecoration(labelText: 'Name', errorText: _nameProblem)),
      TextField(key: const Key('edit-group-about'), controller: _about, maxLength: 2000, minLines: 3, maxLines: 8,
        decoration: const InputDecoration(labelText: 'What is it for? (optional)')),
      if (_problem != null) ProblemText(_problem!),
    ]));
}

/// Private (invite only) or public (listed; people ask to join and an admin approves).
class GroupVisibilityScreen extends StatefulWidget {
  const GroupVisibilityScreen({super.key, required this.group});

  final AgoraGroup group;

  @override
  State<GroupVisibilityScreen> createState() => _GroupVisibilityScreenState();
}

class _GroupVisibilityScreenState extends State<GroupVisibilityScreen> {
  late String _value = widget.group.visibility;
  bool _busy = false;

  Future<void> _save(String? next) async {
    if (next == null || next == _value || _busy) return;
    final before = _value;
    setState(() { _value = next; _busy = true; });
    try {
      await AgoraScope.of(context).agora.groupAdmin.update(widget.group.id, visibility: next);
      if (mounted) {
        showAgoraSnack(context, next == 'public' ? 'The group is now listed in Find groups.'
          : 'The group is now private: only people you invite can join.');
      }
    } catch (e) {
      if (mounted) {
        setState(() => _value = before);
        showAgoraError(context, e, doing: 'change who can find the group');
      }
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Who can find this group')),
    body: RadioGroup<String>(groupValue: _value, onChanged: _save, child: ListView(children: const [
      RadioListTile<String>(key: Key('visibility-private'), value: 'private', title: Text('Private'),
        subtitle: Text('Not listed. People join with an invite or an invite link.')),
      RadioListTile<String>(key: Key('visibility-public'), value: 'public', title: Text('Public'),
        subtitle: Text('Listed in Find groups and search. People ask to join and an admin approves.')),
    ])));
}

/// Banned people, each with a way back.
class GroupBansScreen extends StatelessWidget {
  const GroupBansScreen({super.key, required this.groupId});

  final String groupId;

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora.groupAdmin;
    return Scaffold(
      appBar: AppBar(title: const Text('Banned people')),
      body: AgoraLoader<List<PersonRow>>(
        load: () => api.bans(groupId),
        builder: (context, people, reload) => people.isEmpty ? emptyList('Nobody is banned from this group.')
          : ListView(children: [for (final p in people) ActionRow(title: Text(p.displayName), actions: [
              TextButton(key: Key('group-unban-${p.userId}'), onPressed: () async {
                final done = await confirmAndRun(context, title: 'Lift the ban on ${p.displayName}?',
                  body: 'They stay out of the group until an admin invites them back.', action: 'Lift ban',
                  run: () => api.unban(groupId, p.userId));
                if (done) await reload();
              }, child: Text('Lift ban', semanticsLabel: 'Lift the ban on ${p.displayName}')),
            ])])));
  }
}

/// Invite people the admin is connected with (the server's rule); others can use an invite link.
class InviteConnectionScreen extends StatefulWidget {
  const InviteConnectionScreen({super.key, required this.groupId});

  final String groupId;

  @override
  State<InviteConnectionScreen> createState() => _InviteConnectionScreenState();
}

class _InviteConnectionScreenState extends State<InviteConnectionScreen> {
  final Set<String> _invited = {};
  String? _busy;

  Future<void> _invite(PersonRow p) async {
    setState(() => _busy = p.userId);
    try {
      await AgoraScope.of(context).agora.groupAdmin.invite(widget.groupId, p.userId);
      if (mounted) {
        setState(() => _invited.add(p.userId));
        showAgoraSnack(context, '${p.displayName} is invited. They choose whether to join.');
      }
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: 'invite ${p.displayName}');
    }
    if (mounted) setState(() => _busy = null);
  }

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    return Scaffold(
      appBar: AppBar(title: const Text('Invite a connection')),
      body: AgoraLoader<List<PersonRow>>(
        load: () async {
          final inGroup = {for (final m in await api.groupMembers(widget.groupId)) m.userId};
          return [for (final c in await api.groupAdmin.connections()) if (!inGroup.contains(c.userId)) c];
        },
        builder: (context, people, _) => people.isEmpty
          ? emptyList('Everyone you are connected with is already here, or you have no connections yet. '
              'You can also send an invite link.')
          : ListView(children: [for (final p in people) ActionRow(title: Text(p.displayName), actions: [
              if (_invited.contains(p.userId)) const Text('Invited')
              else OutlinedButton(key: Key('invite-${p.userId}'), onPressed: _busy != null ? null : () => _invite(p),
                child: Text('Invite', semanticsLabel: 'Invite ${p.displayName}')),
            ])])));
  }
}
