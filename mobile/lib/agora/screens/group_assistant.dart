import 'package:material_ui/material_ui.dart';

import '../api/mvp_models.dart';
import '../services.dart';
import '../widgets/errors.dart';

/// Ask the group's AI assistant, or have it summarise the chat. Shown only while AI agents are on.
class GroupAssistantScreen extends StatefulWidget {
  const GroupAssistantScreen({super.key, required this.groupId, required this.groupName});

  final String groupId;
  final String groupName;

  @override
  State<GroupAssistantScreen> createState() => _GroupAssistantScreenState();
}

class _GroupAssistantScreenState extends State<GroupAssistantScreen> {
  final _q = TextEditingController();
  final List<(String, AssistantAnswer?)> _log = [];
  bool _busy = false;
  bool _post = false;

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  Future<void> _run(Future<AssistantAnswer> Function() call, String asked) async {
    setState(() { _busy = true; _log.add((asked, null)); });
    try {
      final a = await call();
      setState(() => _log[_log.length - 1] = (asked, a));
    } catch (e) {
      setState(() => _log[_log.length - 1] =
        (asked, AssistantAnswer(answer: friendlyError(e), label: 'error')));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    return Scaffold(
      appBar: AppBar(title: Text('Assistant · ${widget.groupName}')),
      body: Column(children: [
        Expanded(child: ListView(padding: const EdgeInsets.all(16), children: [
          for (final (q, a) in _log) ...[
            Align(alignment: Alignment.centerRight, child: Card(child: Padding(
              padding: const EdgeInsets.all(12), child: Text(q)))),
            if (a == null) const LinearProgressIndicator()
            else Card(color: Theme.of(context).colorScheme.secondaryContainer, child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(a.label, key: const Key('ai-label'),
                  style: Theme.of(context).textTheme.labelSmall),
                Text(a.answer),
              ]))),
          ],
        ])),
        SwitchListTile(value: _post, onChanged: (v) => setState(() => _post = v),
          title: const Text('Post the answer to the group chat')),
        Padding(padding: const EdgeInsets.fromLTRB(8, 0, 8, 8), child: Row(children: [
          Expanded(child: TextField(controller: _q, maxLength: 4000,
            decoration: const InputDecoration(hintText: 'Ask the group assistant'))),
          IconButton(tooltip: 'Summarise', icon: const Icon(Icons.summarize_outlined),
            onPressed: _busy ? null : () => _run(() => api.summariseGroup(widget.groupId), 'Summarise')),
          IconButton(tooltip: 'Ask', icon: const Icon(Icons.send),
            onPressed: _busy ? null : () {
              final t = _q.text.trim();
              if (t.isEmpty) return;
              _q.clear();
              _run(() => api.askGroupAssistant(widget.groupId, t, post: _post), t);
            }),
        ])),
      ]));
  }
}
