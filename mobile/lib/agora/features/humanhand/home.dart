import 'package:material_ui/material_ui.dart';

import '../../services.dart';
import '../../widgets/agora_glyph.dart';
import '../private/common.dart';
import 'client.dart';
import 'record.dart';

/// Human Hand Record: my records, and starting one.
class HumanHandScreen extends StatelessWidget {
  const HumanHandScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final hh = HumanHandClient(AgoraScope.of(context).agora.http);
    return LoadedPage<(List<HumanRecord>, Pickables)>(
      module: 'humanhand', title: 'Human Hand Record',
      load: () async {
        final (records, picks) = await (hh.list(), hh.pickables()).wait;
        return (records, picks);
      },
      builder: (context, data, reload) {
        final (records, picks) = data;
        final sorted = [...records.where((r) => r.waitingForMe), ...records.where((r) => !r.waitingForMe)];
        return [
          const Para('A record of what people did in AI-assisted work, confirmed by each of them.'),
          const Hint(caution),
          Section(title: 'Your records', children: [
            if (sorted.isEmpty) const Para('No records yet. Start one below.'),
            for (final r in sorted) ListTile(contentPadding: EdgeInsets.zero, leading: const AgoraGlyph('hand'),
              title: Text(r.version > 1 ? '${r.title} (version ${r.version})' : r.title),
              subtitle: Text(r.waitingForMe ? 'Confirm your part' : r.sealed ? 'Sealed' : 'Draft'),
              onTap: () => push(context, HumanRecordScreen(id: r.id), reload)),
          ]),
          _NewRecord(key: const ValueKey('new'), picks: picks, hh: hh, reload: reload),
          const Hint('To check a record file someone gave you, use the website.'),
        ];
      });
  }
}

class _NewRecord extends StatefulWidget {
  const _NewRecord({super.key, required this.picks, required this.hh, required this.reload});

  final Pickables picks;
  final HumanHandClient hh;
  final Future<void> Function() reload;

  @override
  State<_NewRecord> createState() => _NewRecordState();
}

class _NewRecordState extends State<_NewRecord> with Busy {
  final _title = TextEditingController();
  String _group = '', _item = '';

  @override
  void dispose() {
    _title.dispose();
    super.dispose();
  }

  Future<void> _start() async {
    HumanRecord? made;
    final done = await run(() async => made = await widget.hh.create(title: _title.text.trim(),
      groupId: _group.isEmpty ? null : _group, itemId: _item.isEmpty ? null : _item));
    if (!done || !mounted) return;
    _title.clear();
    await push(context, HumanRecordScreen(id: made!.id), widget.reload);
  }

  Widget _choice(String value, List<(String, String)> options, ValueChanged<String> pick) => RadioGroup<String>(
    groupValue: value, onChanged: (v) => setState(() => pick(v ?? '')),
    child: Column(children: [for (final (v, label) in options)
      RadioListTile<String>(contentPadding: EdgeInsets.zero, value: v, title: Text(label))]));

  @override
  Widget build(BuildContext context) => Section(title: 'Start a record', children: [
    const Hint('Name the work, say who did what and how AI was used, then everyone named confirms their part and you seal it.'),
    PrivateField(controller: _title, label: 'Name of the work', max: 300, onChanged: (_) => setState(() {})),
    if (widget.picks.groups.isNotEmpty) ...[
      Semantics(header: true, child: const Text('Group')),
      _choice(_group, [('', 'No group, just me and my connections'),
        for (final g in widget.picks.groups) (g.id, g.name)], (v) => _group = v),
      const Hint('Everyone in the group can see the record and add to it.'),
    ],
    if (widget.picks.titles.isNotEmpty) ...[
      Semantics(header: true, child: const Text('Registered item (optional)')),
      _choice(_item, [('', 'None'), for (final t in widget.picks.titles) (t.id, t.name)], (v) => _item = v),
    ],
    Buttons([FilledButton(onPressed: busy || _title.text.trim().isEmpty ? null : _start,
      child: Text(busy ? 'Starting…' : 'Next: add who did what'))]),
    Problem(problem),
  ]);
}
