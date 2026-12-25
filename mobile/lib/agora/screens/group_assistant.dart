import 'package:material_ui/material_ui.dart';

import '../ai/ai_client.dart';
import '../ai/ai_common.dart';
import '../api/mvp_models.dart';
import '../services.dart';
import '../widgets/parts.dart';

const _delivered = {'response': 'Only you can see this answer.', 'none': 'Only you can see this answer.',
  'posted': 'Posted in the group chat, labelled AI.', 'dm': 'Sent to you as a private message.',
  'queued': 'It will arrive in the chat shortly.'};

/// The group's AI assistant: whether it is on, what it reads, asking it, and (for admins) the switch.
/// Shown only while AI agents are on.
class GroupAssistantScreen extends StatefulWidget {
  const GroupAssistantScreen({super.key, required this.groupId, required this.groupName});

  final String groupId;
  final String groupName;

  @override
  State<GroupAssistantScreen> createState() => _GroupAssistantScreenState();
}

class _GroupAssistantScreenState extends State<GroupAssistantScreen> with AiBusy {
  final _q = TextEditingController();
  final List<(String, AssistantAnswer?, String?)> _log = [];
  bool _asking = false;
  bool _post = false;

  /// Null until it is known (or when it could not be read; the question box still works then).
  GroupAssistantState? _state;
  Object? _loadError;
  bool _started = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_started) return;
    _started = true;
    _load();
  }

  Future<void> _load() async {
    try {
      final state = await aiOf(context).assistant(widget.groupId);
      if (mounted) setState(() { _state = state; _loadError = null; });
    } catch (e) {
      if (mounted) setState(() => _loadError = e);
    }
  }

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  Future<void> _ask(String text, String shown) async {
    final api = AgoraScope.of(context).agora;
    final post = _post && (_state?.replies ?? 'topic') == 'topic';
    setState(() { _asking = true; _log.add((shown, null, null)); });
    try {
      final a = await api.askGroupAssistant(widget.groupId, text, post: post);
      if (mounted) setState(() => _log[_log.length - 1] = (shown, a, null));
    } catch (e) {
      if (mounted) setState(() => _log[_log.length - 1] = (shown, null, aiError(e)));
    } finally {
      if (mounted) setState(() => _asking = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final ai = aiOf(context);
    final a = _state;
    final working = a?.working ?? true;
    final commands = a?.commands ?? const <({String command, String label})>[];
    final canSummarise = a == null || commands.any((c) => c.command == 'summarize');
    return Scaffold(
      appBar: AppBar(title: Text('Assistant · ${widget.groupName}')),
      body: AiPage(children: [
        if (a != null) _About(state: a, busy: busy, onSwitch: (on) => act(() async {
          final next = await ai.setAssistant(widget.groupId, on);
          if (mounted) setState(() => _state = next);
        }, done: on ? 'The assistant is on.' : 'The assistant is off.'))
        else if (_loadError case final Object e)
          PartProblem(text: "Could not load the assistant's settings.", error: e, onRetry: _load),
        problemLine,
        for (final (q, answer, failed) in _log) ...[
          Align(alignment: AlignmentDirectional.centerEnd, child: Padding(
            padding: const EdgeInsets.fromLTRB(48, 8, 16, 0),
            child: Card(margin: EdgeInsets.zero, child: Padding(padding: const EdgeInsets.all(12), child: Text(q))))),
          if (answer != null) ...[
            AiText(answer.answer, label: aiLabel(answer.label)),
            if (_delivered[answer.delivered] case final String where) HelpText('$where AI can be wrong.'),
          ] else if (failed != null)
            Padding(padding: const EdgeInsets.all(16), child: ProblemText(failed))
          else const LinearProgressIndicator(semanticsLabel: 'Thinking'),
        ],
        if (working) ...[
          if (commands.any((c) => c.command != 'summarize')) Buttons([
            for (final c in commands) if (c.command != 'summarize')
              OutlinedButton(onPressed: _asking ? null : () => _ask(c.command, c.label), child: Text(c.label)),
          ]),
          if ((a?.replies ?? 'topic') == 'topic') SwitchListTile(value: _post,
            onChanged: (v) => setState(() => _post = v),
            title: const Text('Post the answer to the group chat')),
          Padding(padding: const EdgeInsets.fromLTRB(16, 0, 16, 0), child: TextField(controller: _q,
            maxLength: 4000, minLines: 1, maxLines: 4,
            decoration: const InputDecoration(labelText: 'Ask the group assistant'))),
          Padding(padding: const EdgeInsets.fromLTRB(16, 0, 16, 8), child: Row(
            mainAxisAlignment: MainAxisAlignment.end, children: [
              if (canSummarise) IconButton(tooltip: 'Summarise', icon: const Icon(Icons.summarize_outlined),
                onPressed: _asking ? null : () => _ask('summarize', 'Summarise')),
              IconButton(tooltip: 'Ask', icon: const Icon(Icons.send), onPressed: _asking ? null : () {
                final t = _q.text.trim();
                if (t.isEmpty) return;
                _q.clear();
                _ask(t, t);
              }),
            ])),
        ],
      ]));
  }
}

class _About extends StatelessWidget {
  const _About({required this.state, required this.busy, required this.onSwitch});

  final GroupAssistantState state;
  final bool busy;
  final ValueChanged<bool> onSwitch;

  @override
  Widget build(BuildContext context) {
    final a = state;
    final humansOnly = a.policy == 'humans_only';
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (a.canManage) SwitchListTile(key: const Key('assistant-switch'), value: a.enabled,
        title: const Text('Assistant in this group'),
        subtitle: Text(humansOnly ? "This group is for humans only. Change the group's AI setting first."
          : 'Members can ask it questions.'),
        onChanged: busy || (humansOnly && !a.enabled) ? null : onSwitch),
      if (!a.working && a.reason != null) Para(a.reason!),
      if (a.working) ...[
        Para('What it can read: ${a.readsNote}'),
        if (a.repliesNote.isNotEmpty) HelpText(a.repliesNote),
        if (a.aiSince != null) HelpText('AI has been allowed here since ${timeText(a.aiSince)}.'),
        if (!a.myOptIn) const HelpText('Your own messages are left out until you turn AI on in My AI.'),
        if (a.skills.isNotEmpty) HelpText('Added skills: ${a.skills.join(', ')}.'),
      ],
      if (a.usage case final PlainUsage u) ExpansionTile(title: const Text('How much this group has used'),
        children: [UsageBars(usage: u)]),
    ]);
  }
}
