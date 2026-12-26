/// The AI parts of a group's page: its bots and the members' own AI apps that may use it.
library;

import 'package:material_ui/material_ui.dart';

import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/parts.dart';
import 'ai_client.dart';
import 'ai_common.dart';
import 'bot_screens.dart';

/// Members see what each bot can read and may allow it their own messages; admins add, set up and remove them.
class GroupBotsPart extends StatelessWidget {
  const GroupBotsPart({super.key, required this.groupId, required this.admin});

  final String groupId;
  final bool admin;

  @override
  Widget build(BuildContext context) => AiPart<List<Bot>>(load: () => aiOf(context).groupBots(groupId),
    problem: 'Could not load the bots.',
    builder: (context, bots, reload) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      SectionTitle('Bots (${bots.length})'),
      for (final b in bots) _BotRow(key: ValueKey(b.id), groupId: groupId, bot: b, admin: b.canManage ?? admin,
        reload: reload),
      if (bots.isEmpty) ListTile(title: Text(admin ? 'No bots yet. Add one to post new papers, run a reading group '
        'or swap skills.' : 'No bots yet. A group admin can add one.')),
      if (admin) Buttons([OutlinedButton(key: const Key('add-bot'),
        onPressed: () async {
          await Navigator.of(context).push(MaterialPageRoute<void>(
            builder: (_) => AddBotScreen(groupId: groupId, installed: {for (final b in bots) b.id})));
          await reload();
        },
        child: const Text('Add a bot'))]),
    ]));
}

class _BotRow extends StatelessWidget {
  const _BotRow({super.key, required this.groupId, required this.bot, required this.admin, required this.reload});

  final String groupId;
  final Bot bot;
  final bool admin;
  final Future<void> Function() reload;

  @override
  Widget build(BuildContext context) {
    final b = bot;
    final s = AgoraScope.of(context);
    final ai = aiOf(context);
    return ActionRow(below: true,
      title: Text(b.name),
      subtitle: Text([
        [b.label, b.reviewLabel, if (!b.active) b.statusLabel].where((x) => x.isNotEmpty).join(' · '),
        if (b.commands.isNotEmpty) b.commands.join(', '),
        ?b.paused,
      ].where((x) => x.isNotEmpty).join('\n')),
      actions: [
        TextButton(onPressed: () async {
          await Navigator.of(context).push(MaterialPageRoute<void>(
            builder: (_) => BotScreen(groupId: groupId, botId: b.id, admin: admin)));
          await reload();
        }, child: Text('Details', semanticsLabel: 'Details of ${b.name}')),
        if (b.active) TextButton(onPressed: () async {
          try {
            s.push.openChat(await s.agora.openBotDm(b.id));
          } catch (e) {
            if (context.mounted) showAgoraError(context, e, doing: 'open that chat');
          }
        }, child: Text('Message', semanticsLabel: 'Message ${b.name}')),
        if (admin) TextButton(onPressed: () async {
          if (await confirmAndRun(context, title: 'Remove ${b.name} from this group?', action: 'Remove',
              danger: true, problem: aiError, run: () => ai.removeBot(groupId, b.id))) {
            await reload();
          }
        }, child: Text('Remove', semanticsLabel: 'Remove ${b.name}')),
      ]);
  }
}

/// AI apps that members connected and let into this group. They act for their member; an admin can take that away.
class GroupAgentsPart extends StatelessWidget {
  const GroupAgentsPart({super.key, required this.groupId, required this.admin});

  final String groupId;
  final bool admin;

  static const _words = {'read': 'read', 'draft': 'draft', 'post': 'post'};

  @override
  Widget build(BuildContext context) => AiPart<List<GroupAgentGrant>>(
    load: () => aiOf(context).groupAgents(groupId), problem: "Could not load members' AI apps.",
    builder: (context, grants, reload) => grants.isEmpty ? const SizedBox.shrink()
      : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const Divider(),
        const SectionTitle("Members' AI apps"),
        for (final g in grants) ActionRow(below: admin,
          title: Text('AI · ${g.agentName}'),
          subtitle: Text("${g.ownerName}'s app · may "
            '${[for (final x in g.scopes) _words[x] ?? ''].where((x) => x.isNotEmpty).join(', ')}'),
          actions: [
            if (admin) TextButton(onPressed: () async {
              if (await confirmAndRun(context, title: 'Remove ${g.agentName} from this group?',
                  body: '${g.ownerName} is told.', action: 'Remove', danger: true, problem: aiError,
                  run: () => aiOf(context).removeGroupAgent(groupId, g.id))) {
                await reload();
              }
            }, child: Text('Remove', semanticsLabel: 'Remove ${g.agentName}')),
          ]),
      ]));
}
