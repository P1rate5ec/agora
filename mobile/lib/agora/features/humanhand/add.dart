import 'package:material_ui/material_ui.dart';

import '../../screens/profile.dart';
import '../../services.dart';
import '../private/common.dart';
import 'client.dart';

/// Says what one person did. Someone else then confirms their own part.
class AddContributionScreen extends StatelessWidget {
  const AddContributionScreen({super.key, required this.record});

  final HumanRecord record;

  @override
  Widget build(BuildContext context) {
    final hh = HumanHandClient(AgoraScope.of(context).agora.http);
    return LoadedPage<(Map<String, String>, Pickables)>(
      module: 'humanhand', title: 'Add what a person did',
      load: () async {
        final (cats, picks) = await (hh.categories(), hh.pickables()).wait;
        return (cats, picks);
      },
      builder: (context, data, _) => [
        _Form(key: const ValueKey('form'), record: record, hh: hh, categories: data.$1, picks: data.$2)]);
  }
}

class _Form extends StatefulWidget {
  const _Form({super.key, required this.record, required this.hh, required this.categories, required this.picks});

  final HumanRecord record;
  final HumanHandClient hh;
  final Map<String, String> categories;
  final Pickables picks;

  @override
  State<_Form> createState() => _FormState();
}

class _FormState extends State<_Form> with Busy {
  final _summary = TextEditingController();
  String _who = '', _category = '';
  DateTime _when = DateTime.now();
  final _evidence = <(String, Named)>[];
  bool _sent = false;

  @override
  void dispose() {
    _summary.dispose();
    super.dispose();
  }

  String get _day => '${_when.year}-${'${_when.month}'.padLeft(2, '0')}-${'${_when.day}'.padLeft(2, '0')}';

  Future<void> _pickDay() async {
    final now = DateTime.now();
    final day = await showDatePicker(context: context, initialDate: _when, firstDate: DateTime(1990), lastDate: now);
    if (day != null && mounted) setState(() => _when = day);
  }

  Future<void> _add() async {
    if (_category.isEmpty) return setState(() => problem = 'Choose what kind of work it was.');
    final done = await run(() => widget.hh.addContribution(widget.record.id, category: _category,
      userId: _who.isEmpty ? null : _who, happenedAt: _day, summary: _summary.text.trim(),
      evidence: [for (final (type, e) in _evidence) {'type': type, 'ref': e.id, 'label': e.name}]));
    if (!done || !mounted) return;
    _sent = true;
    Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) {
    final r = widget.record;
    final people = r.groupId == null ? widget.picks.connections
      : widget.picks.groups.where((g) => g.id == r.groupId).firstOrNull?.members ?? const <Named>[];
    final saved = [
      for (final s in widget.picks.seals) ('seal', s),
      for (final t in widget.picks.titles) ('ipregistry', (id: t.id, name: 'Registered item: ${t.name}')),
    ];
    return KeepTyped(typed: () => !_sent && _summary.text.trim().isNotEmpty, child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Section(title: 'Who did it', children: [
          RadioGroup<String>(groupValue: _who, onChanged: (v) => setState(() => _who = v ?? ''),
            child: Column(children: [
              const RadioListTile<String>(contentPadding: EdgeInsets.zero, value: '', title: Text('Me')),
              for (final p in people) RadioListTile<String>(contentPadding: EdgeInsets.zero, value: p.id,
                title: Text(p.name)),
            ])),
          const Hint('Someone else has to confirm their part before the record can be sealed.'),
        ]),
        Section(title: 'What kind of work', children: [
          RadioGroup<String>(groupValue: _category, onChanged: (v) => setState(() => _category = v ?? ''),
            child: Column(children: [
              for (final e in widget.categories.entries) RadioListTile<String>(contentPadding: EdgeInsets.zero,
                value: e.key, title: Text(e.value)),
            ])),
        ]),
        Section(title: 'When and what', children: [
          Buttons([OutlinedButton(onPressed: _pickDay, child: Text('When: ${dayWords(_day)}'))]),
          const SizedBox(height: 12),
          PrivateField(controller: _summary, label: 'What they did, in a sentence or two', lines: 3, max: 2000),
        ]),
        Section(title: 'Evidence (optional)', children: [
          for (final (type, e) in saved) CheckboxListTile(contentPadding: EdgeInsets.zero,
            controlAffinity: ListTileControlAffinity.leading, title: Text(e.name),
            value: _evidence.any((x) => x.$2.id == e.id),
            onChanged: (v) => setState(() => v == true ? _evidence.add((type, e))
              : _evidence.removeWhere((x) => x.$2.id == e.id))),
          const Hint('To attach the fingerprint of a file, add the contribution on the website.'),
        ]),
        Buttons([FilledButton(onPressed: busy ? null : _add,
          child: Text(busy ? 'Adding…' : 'Add this contribution'))]),
        Problem(problem),
      ]));
  }
}

class AiUseForm extends StatefulWidget {
  const AiUseForm({super.key, required this.record, required this.hh, required this.reload});

  final HumanRecord record;
  final HumanHandClient hh;
  final Future<void> Function() reload;

  @override
  State<AiUseForm> createState() => _AiUseFormState();
}

class _AiUseFormState extends State<AiUseForm> with Busy {
  final _tool = TextEditingController(), _tasks = TextEditingController();
  String? _note;

  @override
  void dispose() {
    _tool.dispose();
    _tasks.dispose();
    super.dispose();
  }

  Future<void> _add() async {
    final done = await run(() => widget.hh.addAiUse(widget.record.id, _tool.text.trim(), splitList(_tasks.text)));
    if (!done) return;
    _tool.clear();
    _tasks.clear();
    await widget.reload();
  }

  Future<void> _import() async {
    var added = 0;
    if (!await run(() async => added = await widget.hh.importAiUses(widget.record.id)) || !mounted) return;
    setState(() => _note = added > 0 ? 'Added $added from your group’s AI log.'
      : 'Your group’s AI log has nothing to add.');
    await widget.reload();
  }

  @override
  Widget build(BuildContext context) => More(title: 'Add how AI was used', children: [
    PrivateField(controller: _tool, label: 'AI tool or assistant', max: 200,
      help: 'The name of the model or assistant.', onChanged: (_) => setState(() {})),
    PrivateField(controller: _tasks, label: 'What it helped with', help: 'Separate tasks with commas.'),
    Buttons([
      OutlinedButton(onPressed: busy || _tool.text.trim().isEmpty ? null : _add, child: const Text('Add AI use')),
      if (widget.record.canImportAi) TextButton(onPressed: busy ? null : _import,
        child: const Text('Bring in our group assistant’s log')),
    ]),
    if (_note != null) Semantics(liveRegion: true, child: Para(_note!)),
    Problem(problem),
  ]);
}
