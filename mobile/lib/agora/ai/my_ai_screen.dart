import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'ai_client.dart';
import 'ai_common.dart';
import 'approvals_screen.dart';
import 'my_ai_assistant.dart';
import 'rooms_screen.dart';

const _tiers = [('fast', 'Quick'), ('standard', 'Normal'), ('deep', 'Thorough (uses more allowance)')];

/// The member's own assistant: on or off, what it may know and do, briefs, drafts and usage.
class MyAiScreen extends StatelessWidget {
  const MyAiScreen({super.key, this.briefId, this.prescreenId});

  /// Opened from a notification: show this brief or this exchange.
  final String? briefId, prescreenId;

  @override
  Widget build(BuildContext context) => AiGate(feature: Feature.agents, title: 'My AI',
    child: _MyAi(briefId: briefId, prescreenId: prescreenId));
}

class _MyAi extends StatefulWidget {
  const _MyAi({this.briefId, this.prescreenId});

  final String? briefId, prescreenId;

  @override
  State<_MyAi> createState() => _MyAiState();
}

class _MyAiState extends State<_MyAi> {
  /// Bumped after something changed, to read the overview again.
  int _version = 0;

  void _changed() => setState(() => _version++);

  @override
  Widget build(BuildContext context) {
    final ai = aiOf(context);
    return Scaffold(
      appBar: AppBar(title: const Text('My AI')),
      body: AgoraLoader<AiSettings>(load: ai.settings, builder: (context, settings, reload) => AiPage(children: [
        const Para('Your own assistant. It is off until you turn it on, and it is always labelled as AI.'),
        _Switches(initial: settings, onChanged: _changed),
        AiPart<AiOverview>(key: ValueKey(_version), load: ai.overview,
          builder: (context, o, reloadOverview) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const SectionTitle('Waiting for you'),
            ListTile(key: const Key('open-drafts'), title: const Text('AI drafts'),
              subtitle: Text(o.pendingApprovals == 0 ? 'No drafts to read'
                : '${o.pendingApprovals} ${o.pendingApprovals == 1 ? 'draft' : 'drafts'} to read'),
              trailing: const Icon(Icons.chevron_right),
              onTap: () async {
                await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const ApprovalsScreen()));
                await reloadOverview();
              }),
            ListTile(title: const Text('AI study rooms'),
              subtitle: Text(o.roomInvites == 0 ? 'Assistants working on one question'
                : '${o.roomInvites} ${o.roomInvites == 1 ? 'invitation' : 'invitations'}'),
              trailing: const Icon(Icons.chevron_right),
              onTap: () async {
                await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const RoomsScreen()));
                await reloadOverview();
              }),
            if (o.optIn && o.assistantName == null) SetUpAssistant(onDone: _changed),
            if (o.optIn && o.assistantName != null) AssistantParts(name: o.assistantName!, onChanged: _changed,
              briefId: widget.briefId, prescreenId: widget.prescreenId),
            const SectionTitle('Usage and limits'),
            UsageBars(usage: o.usage),
          ])),
        const ActivityPart(),
      ])));
  }
}

class _Switches extends StatefulWidget {
  const _Switches({required this.initial, required this.onChanged});

  final AiSettings initial;
  final VoidCallback onChanged;

  @override
  State<_Switches> createState() => _SwitchesState();
}

class _SwitchesState extends State<_Switches> with AiBusy {
  late AiSettings _s = widget.initial;

  @override
  void didUpdateWidget(_Switches old) {
    super.didUpdateWidget(old);
    if (!identical(old.initial, widget.initial)) _s = widget.initial; // pulled to refresh
  }

  Future<void> _save(Map<String, Object?> changes, String done) => act(() async {
    final next = await aiOf(context).saveSettings(changes);
    if (mounted) setState(() => _s = next);
    widget.onChanged();
  }, done: done);

  Future<void> _optIn(bool on) async {
    if (on) return _save({'ai_opt_in': true}, 'AI is on.');
    final ai = aiOf(context);
    AiSettings? next;
    final done = await confirmAndRun(context, title: 'Turn AI off?',
      body: 'Drafts waiting from your assistant are cancelled, it forgets what it remembered, and it leaves '
        'study rooms.',
      action: 'Turn off', problem: aiError, run: () async => next = await ai.saveSettings({'ai_opt_in': false}));
    if (done && mounted) {
      setState(() => _s = next!);
      widget.onChanged();
    }
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    SwitchListTile(key: const Key('ai-opt-in'), value: _s.optIn, onChanged: busy ? null : _optIn,
      title: const Text('Turn AI on for me'),
      subtitle: const Text('It never sends anything in your name without your approval.')),
    const SectionTitle('What it may know about you'),
    Para(_s.sharedFields.isEmpty ? 'Nothing from your profile.'
      : 'From your profile: ${fieldWords(_s.sharedFields)}.'),
    const Para('Messages in groups that allow AI, written while AI was allowed there.'),
    const Para('It never reads your direct messages, and never groups set to humans only.'),
    const HelpText('You choose which profile fields it may use under Settings, Profile visibility.'),
    if (_s.optIn) ...[
      SwitchListTile(key: const Key('allow-prescreen'), value: _s.allowPrescreen,
        title: const Text("Let others' assistants compare notes with mine"),
        subtitle: const Text('A short exchange to see whether a talk would be useful. You read it too.'),
        onChanged: busy ? null : (v) => _save({'allow_prescreen': v}, 'Saved.')),
      SwitchListTile(key: const Key('allow-rooms'), value: _s.allowRooms,
        title: const Text('Let people ask my assistant into study rooms'),
        subtitle: const Text('You are still asked each time.'),
        onChanged: busy ? null : (v) => _save({'allow_rooms': v}, 'Saved.')),
      if (_s.tierChoices.isNotEmpty) ExpansionTile(title: const Text('How thorough it is'), children: [
        for (final c in _s.tierChoices) ChoiceRow(label: c.label, value: _s.tiers[c.key] ?? c.tier, options: _tiers,
          onChanged: busy ? null : (v) => _save({'tiers': {..._s.tiers, c.key: v}}, 'Saved.')),
      ]),
    ],
    problemLine,
  ]);
}
