import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../api/mvp_models.dart';
import '../features/features_hub.dart' show askSecondOpinion;
import '../features/launch_features.dart';
import '../ip/ip.dart' show ipGroupTile;
import '../services.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/safety_menu.dart';
import 'group_assistant.dart';
import 'group_manage.dart';
import 'group_members.dart';
import 'group_share.dart';
import 'support.dart' show agoraWebUrl, webPage;

typedef _Data = ({AgoraGroup group, List<GroupMember> members, List<GroupBot> bots});

/// A group's page: its chat, members, what a member can do, and Manage for admins.
class GroupDetailScreen extends StatelessWidget {
  const GroupDetailScreen({super.key, required this.groupId, this.webBase = agoraWebUrl});

  final String groupId;
  final String webBase;

  /// Members shown on the page itself; everyone is one tap away.
  static const _preview = 5;

  Future<_Data> _load(AgoraServices s) async {
    final g = await s.agora.group(groupId);
    final members = await s.agora.groupMembers(groupId);
    List<GroupBot> bots = const [];
    if (s.launchFeatures.isOn(Feature.bots)) {
      try {
        bots = await s.agora.groupBots(groupId);
      } on Exception {
        bots = const [];
      }
    }
    return (group: g, members: members, bots: bots);
  }

  Future<void> _leave(BuildContext context, AgoraGroup g) async {
    final nav = Navigator.of(context);
    final messenger = ScaffoldMessenger.maybeOf(context);
    final done = await confirmAndRun(context, title: 'Leave ${g.name}?',
      body: 'You stop getting its messages. To come back, you need a new invite or an admin\'s approval.'
        '${g.isAdmin ? '\n\nYou are an admin. Make sure another member can run the group before you go.' : ''}',
      action: 'Leave group', cancel: 'Stay', danger: true,
      problem: (e) => '$e'.contains('only admin')
        ? 'You are the only admin. Make someone else an admin first, or archive the group.' : friendlyError(e),
      run: () => AgoraScope.of(context).agora.leaveGroup(g.id));
    if (!done) return;
    messenger?.showSnackBar(SnackBar(content: Text('You left ${g.name}')));
    if (nav.mounted) nav.pop();
  }

  @override
  Widget build(BuildContext context) {
    final s = AgoraScope.of(context);
    // The app bar is outside the loader: there is always a way back, also while loading or offline.
    return Scaffold(
      appBar: AppBar(title: const Text('Group'), actions: [
        SafetyMenu(name: 'group', onReport: () => reportContent(context, kind: 'group', targetId: groupId),
          onBlock: () => showAgoraSnack(context, 'To stop seeing a group, leave it.')),
      ]),
      body: AgoraLoader<_Data>(load: () => _load(s),
        builder: (context, d, reload) => ListView(padding: const EdgeInsets.only(bottom: 32),
          children: _content(context, d, reload))));
  }

  List<Widget> _content(BuildContext context, _Data d, Future<void> Function() reload) {
    final s = AgoraScope.of(context);
    final g = d.group;
    final theme = Theme.of(context).textTheme;
    // Tools that are not launch core appear only once the server enables them (launch_features.dart).
    final on = s.launchFeatures;
    final link = g.isPublic ? webPage('/join/${Uri.encodeComponent(g.id)}', base: webBase) : null;
    void go(Widget w) => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => w));
    return [
      Padding(padding: const EdgeInsets.fromLTRB(16, 16, 16, 0), child: Semantics(header: true,
        child: Text(g.name, style: theme.headlineSmall))),
      HelpText('${g.isPublic ? 'Public group' : 'Private group'} · ${d.members.length} '
        '${d.members.length == 1 ? 'member' : 'members'}'),
      if (g.description.isNotEmpty) Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
        child: Text(g.description)),
      if (g.sizeNote != null) ListTile(leading: const AgoraGlyph('group'), title: Text(g.sizeNote!)),
      Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 8), child: FilledButton.icon(
        key: const Key('group-chat'), icon: const AgoraGlyph('talk'), label: const Text('Open chat'),
        onPressed: g.chatChannelId == null ? null : () => s.push.openChat(g.chatChannelId))),
      if (g.chatChannelId == null) const HelpText('The group\'s chat is being set up. Pull down to check again.'),
      if (g.isAdmin) ListTile(key: const Key('manage-group'), leading: const AgoraGlyph('setup'),
        title: const Text('Manage group'), subtitle: const Text('Members, join requests, invitations and settings'),
        trailing: const Icon(Icons.chevron_right),
        onTap: () async {
          final nav = Navigator.of(context);
          final archived = await nav.push(MaterialPageRoute<bool>(
            builder: (_) => ManageGroupScreen(groupId: g.id)));
          if (archived == true) {
            if (nav.mounted) nav.pop();
          } else {
            await reload();
          }
        }),
      ListTile(key: const Key('group-share'), leading: const AgoraGlyph('voice'), title: const Text('Share an update'),
        subtitle: const Text('A post on your own feed about the group\'s work'),
        onTap: () => go(ShareUpdateScreen(group: g))),
      if (link != null) ListTile(key: const Key('group-link'), leading: const AgoraGlyph('send'),
        title: const Text('Copy group link'), subtitle: const Text('People who open it can ask to join'),
        onTap: () async {
          await Clipboard.setData(ClipboardData(text: '$link'));
          if (context.mounted) showAgoraSnack(context, 'Group link copied');
        }),
      if (on.isOn('ledger')) ipGroupTile(context, g.id),
      // AI is not mentioned at all while AI agents are switched off (as on the web).
      if (on.isOn(Feature.agents)) ...[
        ListTile(leading: const AgoraGlyph('rule'), title: const Text('AI policy'),
          subtitle: Text(groupAiPolicies[g.aiPolicy] ?? g.aiPolicy),
          trailing: g.isAdmin ? const Icon(Icons.edit_outlined) : null,
          onTap: !g.isAdmin ? null : () => chooseAiPolicy(context, g, reload)),
        ListTile(leading: const AgoraGlyph('help'), title: const Text('Group assistant'),
          subtitle: const Text('Ask a question or get a summary. Answers are labelled AI.'),
          enabled: g.aiPolicy != 'humans_only',
          onTap: () => go(GroupAssistantScreen(groupId: g.id, groupName: g.name))),
      ],
      if (on.isOn(Feature.secondOpinion)) ListTile(leading: const AgoraGlyph('diagnose'),
        title: const Text('Second Opinion'),
        subtitle: const Text('Ask a teammate, then an expert, to check something'),
        onTap: () => askSecondOpinion(context, contextKind: 'group', groupId: g.id)),
      const Divider(),
      SectionTitle('Members (${d.members.length})'),
      for (final m in d.members.take(_preview)) MemberTile(member: m),
      if (d.members.length > _preview) ListTile(key: const Key('all-members'),
        title: Text('See all ${d.members.length} members'), trailing: const Icon(Icons.chevron_right),
        onTap: () async {
          await Navigator.of(context).push(MaterialPageRoute<void>(
            builder: (_) => GroupMembersScreen(groupId: g.id, canManage: g.isAdmin)));
          await reload();
        }),
      if (on.isOn(Feature.bots)) ..._bots(context, d.bots),
      const Divider(),
      ListTile(key: const Key('leave-group'), leading: const AgoraGlyph('withdraw'), title: const Text('Leave group'),
        onTap: () => _leave(context, g)),
    ];
  }

  List<Widget> _bots(BuildContext context, List<GroupBot> bots) {
    final s = AgoraScope.of(context);
    return [
      const Divider(),
      SectionTitle('Bots (${bots.length})'),
      for (final b in bots) ActionRow(leading: const AgoraGlyph('machine'), title: Text(b.name),
        subtitle: Text([b.label, if (b.commands.isNotEmpty) b.commands.join(', ')].join('\n')),
        actions: [TextButton(
          onPressed: () async {
            try {
              s.push.openChat(await s.agora.openBotDm(b.id));
            } catch (e) {
              if (context.mounted) showAgoraError(context, e, doing: 'open that chat');
            }
          },
          child: Text('Message', semanticsLabel: 'Message ${b.name}'))]),
      if (bots.isEmpty) const ListTile(title: Text('No bots installed. Admins add bots on the web.')),
    ];
  }
}
