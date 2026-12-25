/// One connected AI app: its permissions, the groups it may use, and what it did.
library;

import 'package:material_ui/material_ui.dart';

import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'ai_client.dart';
import 'ai_common.dart';

class PermissionsScreen extends StatelessWidget {
  const PermissionsScreen({super.key, required this.app});

  final Connection app;

  @override
  Widget build(BuildContext context) => Scaffold(appBar: AppBar(title: Text('${app.app}: permissions')),
    body: AgoraLoader<ConnectSetup>(load: aiOf(context).connectSetup,
      builder: (context, setup, _) => _Permissions(app: app, scopes: setup.scopes)));
}

class _Permissions extends StatefulWidget {
  const _Permissions({required this.app, required this.scopes});

  final Connection app;
  final List<Scope> scopes;

  @override
  State<_Permissions> createState() => _PermissionsState();
}

class _PermissionsState extends State<_Permissions> with AiBusy {
  late Set<String> _saved = widget.app.scopes.toSet();
  late Set<String> _chosen = {..._saved};

  @override
  void didUpdateWidget(_Permissions old) {
    super.didUpdateWidget(old);
    if (!identical(old.app, widget.app)) {
      _saved = widget.app.scopes.toSet();
      _chosen = {..._saved};
    }
  }

  @override
  Widget build(BuildContext context) {
    final changed = _chosen.length != _saved.length || !_chosen.containsAll(_saved);
    return AiPage(children: [
      Para('What ${widget.app.app} may do. Changes apply at once; it does not have to connect again.'),
      for (final s in widget.scopes) CheckboxListTile(key: Key('scope-${s.scope}'), value: _chosen.contains(s.scope),
        title: Text(s.text),
        subtitle: s.sensitive ? const Text('Think twice: this is off unless you turn it on.') : null,
        onChanged: busy ? null : (v) => setState(() => v == true ? _chosen.add(s.scope) : _chosen.remove(s.scope))),
      if (_chosen.isEmpty) const HelpText('To take everything away, use Disconnect.'),
      problemLine,
      Buttons([FilledButton(key: const Key('save-permissions'),
        onPressed: busy || !changed || _chosen.isEmpty ? null : () async {
          final next = {..._chosen};
          if (await act(() => aiOf(context).setPermissions(widget.app.grantId, next.toList()),
              done: 'Saved. It applies at once.') && mounted) {
            setState(() => _saved = next);
          }
        },
        child: const Text('Save permissions'))]),
    ]);
  }
}

const _levels = [('read', 'Read', 'groups.read'), ('draft', 'Draft', 'drafts.write'), ('post', 'Post', 'groups.post')];

class AppGroupsScreen extends StatelessWidget {
  const AppGroupsScreen({super.key, required this.app});

  final Connection app;

  @override
  Widget build(BuildContext context) => Scaffold(appBar: AppBar(title: Text('${app.app}: groups')),
    body: AgoraLoader<List<AgentGroup>>(load: () => aiOf(context).agentGroups(app.agentId),
      builder: (context, groups, _) => _Groups(app: app, initial: groups)));
}

class _Groups extends StatefulWidget {
  const _Groups({required this.app, required this.initial});

  final Connection app;
  final List<AgentGroup> initial;

  @override
  State<_Groups> createState() => _GroupsState();
}

class _GroupsState extends State<_Groups> with AiBusy {
  late List<AgentGroup> _groups = widget.initial;

  @override
  void didUpdateWidget(_Groups old) {
    super.didUpdateWidget(old);
    if (!identical(old.initial, widget.initial)) _groups = widget.initial; // pulled to refresh
  }

  /// The server takes the whole set at once; what a group no longer allows is not sent back.
  Future<void> _change(AgentGroup group, String key, bool on) async {
    final next = <String, List<String>>{};
    for (final g in _groups) {
      final scopes = {...g.granted};
      if (g.id == group.id) on ? scopes.add(key) : scopes.remove(key);
      final allowed = [for (final x in scopes) if (g.allowed.contains(x)) x];
      if (allowed.isNotEmpty) next[g.id] = allowed;
    }
    await act(() async {
      final saved = await aiOf(context).saveAgentGroups(widget.app.agentId, next);
      if (mounted) setState(() => _groups = saved);
    }, done: 'Saved for ${group.name}.');
  }

  @override
  Widget build(BuildContext context) {
    final missing = [for (final (_, label, need) in _levels)
      if (_groups.any((g) => g.needsPermission.contains(need))) label.toLowerCase()];
    return AiPage(children: [
      Para('${widget.app.app} can use no group until you choose one here. Drafts wait for your OK; posts go out at '
        'once, labelled as AI. Group admins are told.'),
      if (_groups.isEmpty) const HelpText('You are not in a group yet.'),
      problemLine,
      if (missing.isNotEmpty) Para('${widget.app.app} does not have permission to ${missing.join(' or ')} yet, so '
        'ticking those boxes does nothing until it does. Tick it under Permissions.'),
      for (final g in _groups) ...[
        SectionTitle(g.name),
        if (g.allowed.isEmpty) HelpText(g.note.isEmpty ? 'This group allows people only. No AI can use it.' : g.note)
        else ...[
          for (final (key, label, _) in _levels) CheckboxListTile(key: Key('group-${g.id}-$key'),
            value: g.allowed.contains(key) && g.granted.contains(key),
            title: Text(label, semanticsLabel: '$label in ${g.name}'),
            subtitle: g.allowed.contains(key) ? null : const Text('The group does not allow it'),
            onChanged: busy || !g.allowed.contains(key) ? null : (v) => _change(g, key, v == true)),
          if (g.note.isNotEmpty) HelpText(g.note),
        ],
      ],
    ]);
  }
}

class AppActivityScreen extends StatelessWidget {
  const AppActivityScreen({super.key, required this.app});

  final Connection app;

  static const _how = {'denied': 'not allowed', 'limited': 'stopped: too many calls', 'error': 'did not work'};

  @override
  Widget build(BuildContext context) => Scaffold(appBar: AppBar(title: Text('${app.app}: activity')),
    body: AgoraLoader<List<Activity>>(load: () => aiOf(context).appActivity(app.agentId),
      builder: (context, all, _) {
        // Per-tool counting rows are not repeated.
        final rows = [for (final r in all) if (!r.action.startsWith('tool.')) r];
        return rows.isEmpty ? emptyList('Nothing yet.') : ListView(children: [
          for (final r in rows) ListTile(
            title: Text(_how[r.outcome] == null ? r.label : '${r.label} (${_how[r.outcome]})'),
            subtitle: Text(timeText(r.at))),
        ]);
      }));
}
