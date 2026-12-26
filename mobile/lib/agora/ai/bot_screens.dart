/// One bot in a group (what it sees and does, its settings) and adding one.
library;

import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'ai_client.dart';
import 'ai_common.dart';

class BotAbout extends StatelessWidget {
  const BotAbout({super.key, required this.bot});

  final Bot bot;

  @override
  Widget build(BuildContext context) {
    final b = bot;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (b.description.isNotEmpty) Para(b.description),
      HelpText([b.label, b.reviewLabel].where((x) => x.isNotEmpty).join(' · ')),
      if (b.warning != null) Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 4), child: ProblemText(b.warning!)),
      if (b.sees.isNotEmpty) ...[
        const SectionTitle('What this bot can see'),
        for (final x in b.sees) Para('• $x'),
      ],
      if (b.does.isNotEmpty) ...[
        const SectionTitle('What it can do'),
        for (final x in b.does) Para('• $x'),
      ],
      if (b.help.isNotEmpty || b.commands.isNotEmpty) ...[
        const SectionTitle('Commands'),
        for (final h in b.help) Para('${h.command}: ${h.text}'),
        if (b.help.isEmpty) Para(b.commands.join(', ')),
      ],
      if (b.handle.isNotEmpty) HelpText('Write @${b.handle} in the group chat to talk to it.'),
      Padding(padding: const EdgeInsets.symmetric(horizontal: 8), child: ReportContent('bots:bot', b.id, 'this bot')),
    ]);
  }
}

/// A bot's settings, drawn from what the server says it has.
class BotSettingsForm extends StatefulWidget {
  const BotSettingsForm({super.key, required this.bot, required this.submit, required this.onSubmit});

  final Bot bot;
  final String submit;

  /// Gets only what was changed.
  final Future<void> Function(Map<String, Object?> changes) onSubmit;

  @override
  State<BotSettingsForm> createState() => _BotSettingsFormState();
}

class _BotSettingsFormState extends State<BotSettingsForm> with AiBusy {
  late final _fields = widget.bot.fields;
  late final Map<String, Object> _before = {for (final f in _fields) f.key: f.shown(widget.bot.config[f.key])};
  late final Map<String, Object> _values = {..._before};
  late final Map<String, TextEditingController> _texts = {
    for (final f in _fields)
      if (f.type == 'text' || f.type == 'list') f.key: TextEditingController(text: '${_before[f.key]}'),
  };

  @override
  void dispose() {
    for (final c in _texts.values) {
      c.dispose();
    }
    super.dispose();
  }

  Widget _field(SettingField f) {
    if (f.type == 'boolean') {
      return SwitchListTile(value: _values[f.key] == true, title: Text(f.label),
        subtitle: f.help.isEmpty ? null : Text(f.help), onChanged: (v) => setState(() => _values[f.key] = v));
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (f.type == 'choice') ChoiceRow(label: f.label, value: '${_values[f.key]}',
        options: [for (final o in f.options) ('${o.value}', o.label)],
        onChanged: (v) => setState(() => _values[f.key] = v))
      else Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 0), child: TextField(key: Key('setting-${f.key}'),
        controller: _texts[f.key], minLines: 1, maxLines: f.type == 'list' ? 6 : 1,
        // A list's limit is per entry, so it is left to the server.
        maxLength: f.type == 'list' ? null : f.maxLength,
        decoration: InputDecoration(labelText: f.label), onChanged: (v) => _values[f.key] = v)),
      if (f.type == 'list') const HelpText('One per line.'),
      if (f.help.isNotEmpty) HelpText(f.help),
    ]);
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    for (final f in _fields) _field(f),
    problemLine,
    Buttons([FilledButton(key: const Key('bot-submit'),
      onPressed: busy ? null : () => act(() => widget.onSubmit(changedSettings(_fields, _before, _values))),
      child: Text(busy ? 'Working…' : widget.submit))]),
  ]);
}

/// An installed bot: read what it does, share your messages with it, and (admins) change its settings.
class BotScreen extends StatelessWidget {
  const BotScreen({super.key, required this.groupId, required this.botId, required this.admin});

  final String groupId, botId;
  final bool admin;

  @override
  Widget build(BuildContext context) => AiGate(feature: Feature.bots, title: 'Bot',
    child: Scaffold(appBar: AppBar(title: const Text('Bot')),
      body: AgoraLoader<Bot?>(
        load: () async => (await aiOf(context).groupBots(groupId)).where((b) => b.id == botId).firstOrNull,
        builder: (context, b, reload) => b == null ? emptyList('This bot is no longer in the group.')
          : AiPage(children: [
              Padding(padding: const EdgeInsets.fromLTRB(16, 16, 16, 4), child: Semantics(header: true,
                child: Text(b.name, style: Theme.of(context).textTheme.headlineSmall))),
              if (b.paused != null) Para(b.paused!),
              if (b.shadowed.isNotEmpty) Para('Another bot here already answers '
                '${b.shadowed.map((c) => '/${c.replaceFirst('/', '')}').join(', ')}. Write @${b.handle} to reach '
                'this one.'),
              if (b.sharesAll) _Share(groupId: groupId, bot: b, reload: reload),
              BotAbout(bot: b),
              if (b.installedBy != null) HelpText('Added by ${b.installedBy}.'),
              if (b.configLabels.isNotEmpty && !(admin && b.fields.isNotEmpty)) ...[
                const SectionTitle('Settings'),
                for (final c in b.configLabels) Para('${c.label}: ${c.value}'),
              ],
              if (admin && b.fields.isNotEmpty) ...[
                const SectionTitle('Settings'),
                // A new form for new values, so the next save compares with what is saved now.
                BotSettingsForm(key: ValueKey(jsonEncode(b.config)), bot: b, submit: 'Save settings', onSubmit: (changes) async {
                  final messenger = ScaffoldMessenger.maybeOf(context);
                  await aiOf(context).configureBot(groupId, b.id, changes);
                  messenger?.showSnackBar(const SnackBar(content: Text('Settings saved')));
                  await reload();
                }),
              ],
            ]))));
}

class _Share extends StatefulWidget {
  const _Share({required this.groupId, required this.bot, required this.reload});

  final String groupId;
  final Bot bot;
  final Future<void> Function() reload;

  @override
  State<_Share> createState() => _ShareState();
}

class _ShareState extends State<_Share> with AiBusy {
  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    SwitchListTile(key: const Key('share-messages'), value: widget.bot.mineShared,
      title: Text('Share my messages with ${widget.bot.name}'),
      subtitle: const Text('Off: it only gets what you address to it.'),
      onChanged: busy ? null : (v) async {
        await act(() => aiOf(context).shareWithBot(widget.groupId, widget.bot.id, v), done: 'Saved');
        await widget.reload();
      }),
    problemLine,
  ]);
}

/// The bots that can be added to a group, then the chosen one with its settings.
class AddBotScreen extends StatelessWidget {
  const AddBotScreen({super.key, required this.groupId, required this.installed});

  final String groupId;
  final Set<String> installed;

  @override
  Widget build(BuildContext context) => AiGate(feature: Feature.bots, title: 'Add a bot',
    child: Scaffold(appBar: AppBar(title: const Text('Add a bot')),
      body: AgoraLoader<List<Bot>>(load: aiOf(context).botDirectory,
        builder: (context, all, reload) {
          final rest = [for (final b in all) if (!installed.contains(b.id)) b];
          return rest.isEmpty ? emptyList('Every available bot is already here.') : ListView(children: [
            for (final b in rest) ListTile(title: Text(b.name),
              subtitle: Text([b.description, b.reviewLabel].where((x) => x.isNotEmpty).join('\n')),
              trailing: const Icon(Icons.chevron_right),
              onTap: () async {
                final nav = Navigator.of(context);
                final added = await nav.push(MaterialPageRoute<bool>(
                  builder: (_) => _ConfirmBot(groupId: groupId, bot: b)));
                if (added == true && nav.mounted) nav.pop();
              }),
          ]);
        })));
}

class _ConfirmBot extends StatelessWidget {
  const _ConfirmBot({required this.groupId, required this.bot});

  final String groupId;
  final Bot bot;

  @override
  Widget build(BuildContext context) => Scaffold(appBar: AppBar(title: Text('Add ${bot.name}')),
    body: AiPage(children: [
      BotAbout(bot: bot),
      BotSettingsForm(bot: bot, submit: 'Add to group', onSubmit: (config) async {
        final nav = Navigator.of(context);
        final messenger = ScaffoldMessenger.maybeOf(context);
        await aiOf(context).installBot(groupId, bot.id, config);
        messenger?.showSnackBar(SnackBar(content: Text('${bot.name} was added')));
        nav.pop(true);
      }),
    ]));
}
