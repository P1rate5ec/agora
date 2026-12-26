import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'ai_client.dart';
import 'ai_common.dart';
import 'approvals_screen.dart';
import 'connected_app_screens.dart';

/// Steps per app, as on the web (web/src/components/connectai/SetupCard.tsx).
const _steps = <(String, List<String>)>[
  ('Claude', [
    'On claude.ai or in the Claude desktop app, open Customize, then Connectors.',
    'Choose Add custom connector and paste your Agora link. Name it Agora if asked.',
    'Choose Add, then Connect. Agora opens in your browser and asks what Claude may do. Allow it, and you are done.',
  ]),
  ('ChatGPT', [
    'On chatgpt.com, open Plugins, choose the plus button, then Add custom MCP server.',
    'Name it Agora, paste your Agora link as the server URL and choose OAuth sign-in.',
    'Accept the warning about custom servers and choose Create as a plugin.',
    'Install the plugin and sign in. Agora asks what ChatGPT may do. Allow it, and you are done.',
  ]),
  ('Claude Code, Cursor, VS Code and others', [
    'These run on a computer. Open "Connect your AI" on the Agora website there; it has the steps and one-tap '
      'buttons for them.',
  ]),
];

/// "Connect your AI": Agora inside the assistant the member already uses, and what each connected app may do.
class ConnectedAiScreen extends StatelessWidget {
  const ConnectedAiScreen({super.key});

  @override
  Widget build(BuildContext context) => const AiGate(feature: Feature.byoagent, title: 'Connected AIs',
    child: _Connected());
}

class _Connected extends StatelessWidget {
  const _Connected();

  @override
  Widget build(BuildContext context) {
    final ai = aiOf(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Connected AIs')),
      body: AgoraLoader<List<Connection>>(load: ai.connected, builder: (context, apps, reload) {
        final drafts = apps.fold(0, (n, c) => n + c.pendingDrafts);
        Future<void> open(Widget screen) async {
          await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => screen));
          await reload();
        }
        return AiPage(children: [
          if (drafts > 0) ListTile(title: Text('$drafts ${drafts == 1 ? 'draft is' : 'drafts are'} waiting for your OK'),
            subtitle: const Text('Nothing is sent until you approve it.'), trailing: const Icon(Icons.chevron_right),
            onTap: () => open(const ApprovalsScreen())),
          const SectionTitle('Connected AI apps'),
          if (apps.isEmpty) const HelpText('No app is connected yet. Follow the steps below; it appears here when you '
            'allow it. Pull down to check again.'),
          for (final c in apps) _AppCard(key: ValueKey(c.grantId), app: c, open: open, reload: reload),
          const SectionTitle('Add Agora to your AI'),
          const Para('You start in the AI app, not here: give it your Agora link. It then opens Agora in your browser, '
            'where you choose what it may do. Free for individuals.'),
          AiPart<ConnectSetup>(load: ai.connectSetup, problem: 'Could not load your Agora link.',
            builder: (context, setup, _) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 4), child: ReadText(setup.url)),
              Buttons([FilledButton(key: const Key('copy-link'), onPressed: () async {
                await Clipboard.setData(ClipboardData(text: setup.url));
                if (context.mounted) showAgoraSnack(context, 'Link copied');
              }, child: const Text('Copy your Agora link'))]),
              for (final (app, steps) in _steps) ExpansionTile(title: Text(app), children: [
                for (final (i, step) in steps.indexed)
                  ListTile(leading: steps.length == 1 ? null : Text('${i + 1}.'), title: Text(step)),
              ]),
              ExpansionTile(title: const Text('Permissions an AI app can ask for'), children: [
                for (final s in setup.scopes) ListTile(title: Text(s.text),
                  subtitle: s.sensitive ? const Text('Off unless you turn it on') : null),
              ]),
            ])),
          const SectionTitle('Usage'),
          AiPart<({String plan, int calls, bool metered, int perDay})>(load: ai.appUsage,
            builder: (context, u, _) => Para('Plan: ${u.plan}. Your AI apps used Agora ${u.calls} times in the last '
              '30 days.${u.metered ? ' Business plans are billed by use.' : ' Free plan: up to ${u.perDay} calls a day.'}')),
          const SectionTitle('What a connected AI can and cannot do'),
          const Para('• It acts for you and is always labelled as AI. What it does is logged, and you can read it '
            'under each app.'),
          const Para('• It can never send or accept connect requests, pay, release deal money, vote or sign. It '
            'drafts; you approve.'),
          const Para('• It sees only the profile fields you chose to share with AI, and other people only by their '
            'public profile or pen name.'),
          const Para('• It reaches a group only when you choose that group for it, and never a group set to people '
            'only.'),
          const Para('• You can disconnect an app at any time, and it loses access at once.'),
        ]);
      }));
  }
}

class _AppCard extends StatelessWidget {
  const _AppCard({super.key, required this.app, required this.open, required this.reload});

  final Connection app;
  final Future<void> Function(Widget) open;
  final Future<void> Function() reload;

  @override
  Widget build(BuildContext context) {
    final c = app;
    final ai = aiOf(context);
    return Card(margin: const EdgeInsets.fromLTRB(12, 4, 12, 4), child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        ListTile(title: Text('${c.app} · AI${c.verified ? '' : ' · unverified app'}'),
          subtitle: Text([
            'Connected ${agoWords(c.connectedAt)}',
            c.lastUsedAt == null ? 'not used yet' : 'last used ${agoWords(c.lastUsedAt)}',
            if (c.groups.isNotEmpty) 'can use: ${c.groups.join(', ')}',
          ].join(' · '))),
        Buttons([
          TextButton(onPressed: () => open(PermissionsScreen(app: c)),
            child: Text('Permissions', semanticsLabel: 'Permissions of ${c.app}')),
          TextButton(onPressed: () => open(AppGroupsScreen(app: c)),
            child: Text('Groups', semanticsLabel: 'Groups ${c.app} can use')),
          TextButton(onPressed: () => open(AppActivityScreen(app: c)),
            child: Text('What it did', semanticsLabel: 'What ${c.app} did')),
          TextButton(key: Key('disconnect-${c.grantId}'), onPressed: () async {
            if (await confirmAndRun(context, title: 'Disconnect ${c.app}?', body: 'It loses access at once.',
                action: 'Yes, disconnect', danger: true, problem: aiError, run: () => ai.disconnect(c.grantId))) {
              await reload();
            }
          }, child: Text('Disconnect', semanticsLabel: 'Disconnect ${c.app}')),
        ]),
      ]));
  }
}
