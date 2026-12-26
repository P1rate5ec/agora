/// Choosing people by name from connections and groups, for a new conversation or group.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api.dart' show Person;
import '../client.dart';
import '../errors.dart';
import 'parts.dart';

/// A search field and the people it finds. [chosen] (id to name) is changed in place; [onChanged] tells the screen.
class PersonPicker extends StatefulWidget {
  const PersonPicker({super.key, required this.device, required this.chosen, required this.max, required this.onChanged, this.exclude = const {}, this.header});

  final SecureDevice device;
  final Map<String, String> chosen;
  final int max;
  final Set<String> exclude;
  final VoidCallback onChanged;
  final Widget? header;

  @override
  State<PersonPicker> createState() => _PersonPickerState();
}

class _PersonPickerState extends State<PersonPicker> {
  final _q = TextEditingController();
  List<Person>? _found;
  bool _more = false;
  String? _problem;
  Timer? _wait;
  int _turn = 0;

  @override
  void initState() {
    super.initState();
    unawaited(_look());
  }

  @override
  void dispose() {
    _wait?.cancel();
    _q.dispose();
    super.dispose();
  }

  Future<void> _look() async {
    final turn = ++_turn;
    try {
      final r = await widget.device.people(_q.text.trim());
      if (mounted && turn == _turn) setState(() { _found = r.people; _more = r.more; _problem = null; });
    } on Object catch (e) {
      if (mounted && turn == _turn) setState(() => _problem = secureProblem(e));
    }
  }

  @override
  Widget build(BuildContext context) {
    final chosen = widget.chosen, found = _found;
    final rows = [for (final p in found ?? const <Person>[]) if (!widget.exclude.contains(p.userId) && !chosen.containsKey(p.userId)) p];
    Widget row(String id, String name, {bool ready = true}) {
      final on = chosen.containsKey(id);
      return CheckboxListTile(key: ValueKey('person-$id'), value: on, title: Text(name), subtitle: ready ? null : const Text('Has not set up secure messages yet'),
        onChanged: !on && chosen.length >= widget.max ? null : (v) {
          setState(() => v == true ? chosen[id] = name : chosen.remove(id));
          widget.onChanged();
        });
    }
    return ListView(children: [
      ?widget.header,
      Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: TextField(key: const Key('person-find'), controller: _q, autocorrect: false,
        decoration: const InputDecoration(labelText: 'Find someone'), onChanged: (_) {
          _wait?.cancel();
          _wait = Timer(const Duration(milliseconds: 250), _look);
        })),
      if (_problem != null) Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: ActionRow(title: ProblemText(_problem!),
        actions: [TextButton(onPressed: _look, child: const Text('Try again'))])),
      for (final e in chosen.entries.toList()) row(e.key, e.value),
      for (final p in rows) row(p.userId, p.name, ready: p.hasDevice),
      if (found == null && _problem == null) const Padding(padding: EdgeInsets.all(32), child: Center(child: CircularProgressIndicator())),
      if (found != null && rows.isEmpty && chosen.isEmpty) Padding(padding: const EdgeInsets.all(24), child: Text(_q.text.isEmpty ? 'Nobody yet.'
        : 'Nobody by that name among your connections and groups.', textAlign: TextAlign.center)),
      if (_more) const HelpText('Type a name to see more people.'),
    ]);
  }
}

/// Pops with the thread to open.
class NewConversationScreen extends StatefulWidget {
  const NewConversationScreen({super.key, required this.device, required this.maxGroup});

  final SecureDevice device;
  final int maxGroup;

  @override
  State<NewConversationScreen> createState() => _NewConversationScreenState();
}

class _NewConversationScreenState extends State<NewConversationScreen> with SecureWork {
  final Map<String, String> _chosen = {};
  final _title = TextEditingController();

  @override
  void dispose() {
    _title.dispose();
    super.dispose();
  }

  Future<void> _start() async {
    String? thread;
    await work(() async {
      final one = _chosen.entries.first;
      final c = _chosen.length > 1 ? await widget.device.startGroup([..._chosen.keys], _title.text) : await widget.device.openDirect(one.key, one.value);
      thread = c.thread;
    });
    if (thread != null && mounted) Navigator.of(context).pop(thread);
  }

  @override
  Widget build(BuildContext context) => SecurePage(device: widget.device, title: (_) => const Text('New conversation'), body: (context) {
    final group = _chosen.length > 1;
    return Column(children: [
      Expanded(child: PersonPicker(device: widget.device, chosen: _chosen, max: widget.maxGroup - 1, onChanged: () => setState(() {}),
        header: Column(children: [
          HelpText('Your connections and people in your groups. Choose one person, or up to ${widget.maxGroup - 1} for a small group.', padding: const EdgeInsets.fromLTRB(16, 12, 16, 4)),
          if (group) Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: TextField(key: const Key('group-title'), controller: _title, maxLength: 80,
            enableIMEPersonalizedLearning: false, decoration: const InputDecoration(labelText: 'Name of the group (optional)', helperMaxLines: 6,
              helperText: 'Encrypted with your first message: Agora never sees it. Everyone you chose must accept before they get messages.'))),
        ]))),
      if (problem != null) Padding(padding: const EdgeInsets.all(12), child: ProblemText(problem!.message)),
      Padding(padding: const EdgeInsets.all(12), child: SizedBox(width: double.infinity, child: FilledButton(key: const Key('start'),
        onPressed: busy || _chosen.isEmpty ? null : _start, child: Text(busy ? 'Working…' : group ? 'Start group' : 'Open conversation')))),
    ]);
  });
}
