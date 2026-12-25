import 'package:material_ui/material_ui.dart';

import '../../api/agora_models.dart';
import '../../services.dart';
import '../private/common.dart';
import 'client.dart';
import 'project.dart';
import 'words.dart';

const _goalMax = 4000;

/// Ask a lab for a model, in the group's own words.
class FtRequestScreen extends StatelessWidget {
  const FtRequestScreen({super.key, required this.lab, required this.options});

  final Lab lab;
  final LabOptions options;

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    return LoadedPage<List<AgoraGroup>>(module: 'ftlabs', title: 'Ask ${lab.name}', load: api.myGroups,
      builder: (context, groups, _) => [
        _Form(key: const ValueKey('form'), lab: lab, options: options, groups: groups, ft: FtLabsClient(api.http))]);
  }
}

class _Form extends StatefulWidget {
  const _Form({super.key, required this.lab, required this.options, required this.groups, required this.ft});

  final Lab lab;
  final LabOptions options;
  final List<AgoraGroup> groups;
  final FtLabsClient ft;

  @override
  State<_Form> createState() => _FormState();
}

class _FormState extends State<_Form> with Busy {
  final _does = TextEditingController(), _data = TextEditingController(), _good = TextEditingController();
  String _group = '', _model = '';
  late String _place = widget.options.locations.firstOrNull ?? 'agora_managed';
  bool _sent = false;

  @override
  void dispose() {
    _does.dispose();
    _data.dispose();
    _good.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    final goal = [_does.text.trim(), if (_data.text.trim().isNotEmpty) 'Our data: ${_data.text.trim()}',
      if (_good.text.trim().isNotEmpty) 'A good result: ${_good.text.trim()}'].join('\n\n');
    final missing = _group.isEmpty ? 'Choose the group this is for.'
      : _does.text.trim().length < 10 ? 'Say in a sentence what the model should do.'
      : goal.length > _goalMax ? 'This is too long. Shorten it a little.' : null;
    if (missing != null) return setState(() => problem = missing);
    String? id;
    final done = await run(() async => id = await widget.ft.request(widget.lab.id, groupId: _group, goal: goal,
      baseModel: _model, location: _place));
    if (!done || !mounted) return;
    _sent = true;
    await Navigator.of(context).pushReplacement(
      MaterialPageRoute<void>(builder: (_) => FtProjectScreen(id: id!)));
  }

  Widget _choice(String label, String value, List<(String, String)> options, ValueChanged<String> pick) =>
    Section(title: label, children: [RadioGroup<String>(groupValue: value,
      onChanged: (v) => setState(() => pick(v ?? '')),
      child: Column(children: [for (final (v, text) in options)
        RadioListTile<String>(contentPadding: EdgeInsets.zero, value: v, title: Text(text))]))]);

  @override
  Widget build(BuildContext context) {
    final o = widget.options;
    return KeepTyped(typed: () => !_sent && [_does, _data, _good].any((c) => c.text.trim().isNotEmpty),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (widget.groups.isEmpty) const Section(children: [Para('You are not in a group yet. A request is made for a group.')])
        else _choice('Group', _group, [for (final g in widget.groups) (g.id, g.name)], (v) => _group = v),
        Section(children: [
          PrivateField(controller: _does, label: 'What should the model do?', lines: 3, max: 1800,
            help: 'For example: read our field notes and suggest a species name.'),
          PrivateField(controller: _data, label: 'What data do you have? (optional)', lines: 3, max: 1800,
            help: 'Describe it only. Do not paste the data here.'),
          PrivateField(controller: _good, label: 'How will you know it is good? (optional)', lines: 3, max: 1800,
            help: 'For example: right in 8 of 10 cases on questions we wrote.'),
        ]),
        if (o.baseModels.isNotEmpty) _choice('Starting model', _model,
          [('', 'Let the lab choose'), for (final m in o.baseModels) (m.key, m.label)], (v) => _model = v),
        if (o.locations.length > 1) _choice('Where may it be trained?', _place,
          [for (final l in o.locations) (l, placeWords(l))], (v) => _place = v),
        const Hint('Nothing is trained and nothing costs money until your group agrees to the lab’s plan.'),
        FilledButton(onPressed: busy || widget.groups.isEmpty ? null : _send,
          child: Text(busy ? 'Sending…' : 'Send request')),
        Problem(problem),
      ]));
  }
}
