import 'package:material_ui/material_ui.dart';

import '../api/group_admin.dart';
import '../api/questions.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'questions_community.dart';

/// A member id out of a pasted profile link (`…/profile/<id>`), or the id itself. Empty when there is none.
String memberIdFrom(String pasted) =>
  pasted.trim().split('/profile/').last.split(RegExp(r'[?#/\s]')).first;

/// Community admins: name, purpose and rules (Agora staff review changes to a live community), admins and bans.
class ManageCommunityScreen extends StatelessWidget {
  const ManageCommunityScreen({super.key, required this.slug, this.onChanged});

  final String slug;

  /// The community as it is after a change (the header behind this screen follows it).
  final ValueChanged<QuestionCommunity>? onChanged;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text('Manage a/$slug')),
    body: AgoraLoader<QuestionCommunity>(
      load: () => AgoraScope.of(context).agora.questions.community(slug),
      builder: (context, c, reload) => c.isAdmin
        ? _Manage(community: c, onChanged: onChanged)
        : emptyList('Only admins of a/$slug can manage it.')));
}

class _Manage extends StatefulWidget {
  const _Manage({required this.community, this.onChanged});

  final QuestionCommunity community;
  final ValueChanged<QuestionCommunity>? onChanged;

  @override
  State<_Manage> createState() => _ManageState();
}

class _ManageState extends State<_Manage> {
  late QuestionCommunity _c = widget.community;

  @override
  void didUpdateWidget(_Manage old) {
    super.didUpdateWidget(old);
    if (!identical(old.community, widget.community)) _c = widget.community;
  }

  void _set(QuestionCommunity c) {
    setState(() => _c = c);
    widget.onChanged?.call(c);
  }

  Future<void> _edit() async {
    final next = await Navigator.of(context).push(MaterialPageRoute<QuestionCommunity>(
      builder: (_) => EditCommunityScreen(community: _c)));
    if (next == null || !mounted) return;
    _set(next);
    showAgoraSnack(context, next.pendingEdit != null
      ? 'Sent to Agora staff. The live text stays until they accept the change.' : 'Saved.');
  }

  Future<void> _add() async {
    final next = await Navigator.of(context).push(MaterialPageRoute<QuestionCommunity>(
      builder: (_) => AddCommunityAdminScreen(community: _c)));
    if (next == null || !mounted) return;
    _set(next);
    showAgoraSnack(context, 'Admin added. They were notified.');
  }

  Future<void> _remove(CommunityAdmin a) async {
    final owner = a.role == 'owner';
    final name = a.displayName.isEmpty ? 'this member' : a.displayName;
    QuestionCommunity? next;
    final done = await confirmAndRun(context,
      title: owner ? 'Step down as owner?' : 'Remove $name as admin?',
      body: owner ? 'The longest-serving admin takes over.' : null,
      action: owner ? 'Step down' : 'Remove', danger: true,
      problem: (e) => '$e'.contains('add another admin')
        ? 'You are the only admin. Add another admin before you step down.' : friendlyError(e),
      run: () async {
        next = await AgoraScope.of(context).agora.questions.removeCommunityAdmin(_c.slug, a.userId);
      });
    if (!done || next == null || !mounted) return;
    _set(next!);
    showAgoraSnack(context, owner ? 'You stepped down.' : 'Updated.');
    if (!next!.isAdmin) Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) {
    final c = _c;
    final waiting = c.pendingEdit;
    return ListView(children: [
      HelpText('You are ${c.role == 'owner' ? 'the owner' : 'an admin'}. ${membersLabel(c.members)}. '
        "Agora's own rules and staff decisions still apply.", padding: const EdgeInsets.fromLTRB(16, 16, 16, 0)),
      if (waiting != null) _Waiting(community: c, edit: waiting),
      const SectionTitle('Details'),
      ActionRow(title: Text(c.name), subtitle: Text(c.description.isEmpty ? 'No description' : c.description),
        actions: [TextButton(key: const Key('community-edit'), onPressed: _edit,
          child: const Text('Edit', semanticsLabel: 'Edit name, purpose and rules'))]),
      const SectionTitle('Admins'),
      for (final a in c.admins) ActionRow(
        title: Text(a.displayName.isEmpty ? 'Member' : a.displayName),
        subtitle: Text(a.role == 'owner' ? 'Owner' : 'Admin'),
        actions: [if (c.role == 'owner' || a.role != 'owner') TextButton(key: Key('admin-remove-${a.userId}'),
          onPressed: () => _remove(a),
          child: Text(a.role == 'owner' ? 'Step down' : 'Remove',
            semanticsLabel: a.role == 'owner' ? 'Step down as owner'
              : 'Remove ${a.displayName.isEmpty ? 'this member' : a.displayName} as admin'))]),
      ListTile(key: const Key('community-add-admin'), leading: const Icon(Icons.person_add_alt),
        title: const Text('Add an admin'), onTap: _add),
      HelpText('Only members who joined ${c.label} can become admins. Stepping down as owner hands the community '
        'to the longest-serving admin.'),
      const SectionTitle('Moderation'),
      ListTile(key: const Key('community-manage-bans'), leading: const Icon(Icons.block),
        title: const Text('Banned from posting'), trailing: const Icon(Icons.chevron_right),
        onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(
          builder: (_) => CommunityBansScreen(community: c)))),
      const SizedBox(height: 32),
    ]);
  }
}

/// A change of a live community's text that Agora staff have not accepted yet.
class _Waiting extends StatelessWidget {
  const _Waiting({required this.community, required this.edit});

  final QuestionCommunity community;
  final CommunityEdit edit;

  @override
  Widget build(BuildContext context) {
    final c = community;
    final parts = [
      if (edit.name != null) ('Name', c.name),
      if (edit.description != null) ('What it is for', c.description),
      if (edit.rules != null) ('Rules', c.rules),
    ];
    final names = [for (final p in parts) p.$1.toLowerCase()].join(', ');
    return Card(key: const Key('community-pending'), margin: const EdgeInsets.fromLTRB(16, 16, 16, 0),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const SectionTitle('Changes waiting for Agora staff review'),
        HelpText('Members still see the live text ($names) until staff accept your change'
          '${edit.at == null ? '' : ' (sent ${agoWords(edit.at)})'}. Saving again replaces the waiting change.'),
        ExpansionTile(title: const Text('Live text now'), expandedCrossAxisAlignment: CrossAxisAlignment.start,
          childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12), children: [
            for (final (label, live) in parts) ...[
              Text(label, style: Theme.of(context).textTheme.labelLarge),
              SelectableText(live.isEmpty ? '(empty)' : live),
              const SizedBox(height: 8),
            ]]),
      ]));
  }
}

/// Name, purpose and rules. Starts from the change that is waiting, if there is one. Pops the saved community.
class EditCommunityScreen extends StatefulWidget {
  const EditCommunityScreen({super.key, required this.community});

  final QuestionCommunity community;

  @override
  State<EditCommunityScreen> createState() => _EditCommunityScreenState();
}

class _EditCommunityScreenState extends State<EditCommunityScreen> {
  late final _name = TextEditingController(text: widget.community.pendingEdit?.name ?? widget.community.name);
  late final _about = TextEditingController(
    text: widget.community.pendingEdit?.description ?? widget.community.description);
  late final _rules = TextEditingController(text: widget.community.pendingEdit?.rules ?? widget.community.rules);
  bool _busy = false;
  String? _nameProblem;
  String? _problem;

  @override
  void dispose() {
    _name.dispose();
    _about.dispose();
    _rules.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final name = _name.text.trim();
    setState(() { _nameProblem = name.length < 3 ? 'At least 3 characters' : null; _problem = null; });
    if (_nameProblem != null) return;
    setState(() => _busy = true);
    try {
      final next = await AgoraScope.of(context).agora.questions.editCommunity(widget.community.slug,
        name: name, description: _about.text.trim(), rules: _rules.text.trim());
      if (mounted) Navigator.pop(context, next);
    } catch (e) {
      if (mounted) setState(() { _busy = false; _problem = friendlyError(e); });
    }
  }

  @override
  Widget build(BuildContext context) {
    final live = widget.community.approved;
    return Scaffold(
      appBar: AppBar(title: Text('Edit ${widget.community.label}')),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        TextField(key: const Key('community-edit-name'), controller: _name, maxLength: 80,
          decoration: InputDecoration(labelText: 'Name', errorText: _nameProblem)),
        TextField(key: const Key('community-edit-about'), controller: _about, maxLength: 500, minLines: 3, maxLines: 6,
          decoration: const InputDecoration(labelText: 'What it is for')),
        TextField(key: const Key('community-edit-rules'), controller: _rules, maxLength: 5000, minLines: 5,
          maxLines: 14, decoration: const InputDecoration(labelText: 'Rules')),
        if (live) const HelpText('Name, description and rules changes go live once Agora staff accept them.',
          padding: EdgeInsets.symmetric(vertical: 8)),
        if (_problem != null) Padding(padding: const EdgeInsets.only(bottom: 8), child: ProblemText(_problem!)),
        FilledButton(key: const Key('community-edit-save'), onPressed: _busy ? null : _save,
          child: Text(_busy ? 'Saving…' : live ? 'Send for review' : 'Save')),
      ]));
  }
}

/// Pick a connection, or paste a member's profile link. Pops the changed community.
class AddCommunityAdminScreen extends StatefulWidget {
  const AddCommunityAdminScreen({super.key, required this.community});

  final QuestionCommunity community;

  @override
  State<AddCommunityAdminScreen> createState() => _AddCommunityAdminScreenState();
}

class _AddCommunityAdminScreenState extends State<AddCommunityAdminScreen> {
  final _link = TextEditingController();
  bool _busy = false;
  String? _problem;

  @override
  void dispose() {
    _link.dispose();
    super.dispose();
  }

  Future<void> _add(String userId) async {
    if (userId.isEmpty) {
      setState(() => _problem = "Paste a member's profile link first.");
      return;
    }
    setState(() { _busy = true; _problem = null; });
    try {
      final next = await AgoraScope.of(context).agora.questions.addCommunityAdmin(widget.community.slug, userId);
      if (mounted) Navigator.pop(context, next);
    } catch (e) {
      if (!mounted) return;
      final text = '$e';
      setState(() {
        _busy = false;
        _problem = text.contains('only members who joined')
            ? 'Only members who joined ${widget.community.label} can become its admins. Ask them to join first.'
          : text.contains('member not found') ? 'No member was found for that link.'
          : friendlyError(e);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    final already = {for (final a in widget.community.admins) a.userId};
    return Scaffold(
      appBar: AppBar(title: const Text('Add an admin')),
      body: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (_problem != null) Padding(padding: const EdgeInsets.fromLTRB(16, 12, 16, 0), child: ProblemText(_problem!)),
        Expanded(child: AgoraLoader<List<PersonRow>>(
          load: () async => [for (final p in await api.groupAdmin.connections()) if (!already.contains(p.userId)) p],
          builder: (context, people, _) => ListView(children: [
            Padding(padding: const EdgeInsets.fromLTRB(16, 16, 16, 0), child: TextField(
              key: const Key('admin-link'), controller: _link, maxLength: 200, autocorrect: false,
              decoration: const InputDecoration(labelText: "Member's profile link", counterText: ''))),
            Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 0), child: Align(
              alignment: AlignmentDirectional.centerStart, child: FilledButton(key: const Key('admin-link-add'),
                onPressed: _busy ? null : () => _add(memberIdFrom(_link.text)), child: const Text('Add admin')))),
            const SectionTitle('Your connections'),
            if (people.isEmpty) const HelpText('No connections to choose from. Paste a profile link instead.'),
            for (final p in people) ActionRow(title: Text(p.displayName), actions: [
              OutlinedButton(key: Key('admin-add-${p.userId}'), onPressed: _busy ? null : () => _add(p.userId),
                child: Text('Add', semanticsLabel: 'Make ${p.displayName} an admin'))]),
            HelpText('Only members who joined ${widget.community.label} can become admins.'),
          ]))),
      ]));
  }
}
