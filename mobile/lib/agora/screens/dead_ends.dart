import 'package:material_ui/material_ui.dart';

import '../api/dead_ends.dart';
import '../features/feature_forms.dart';
import '../features/feature_parts.dart';
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';

typedef _Rows = ({List<DeadEnd> items, String me});

/// What did not work: the member's own notes, their connections' and the public ones.
class DeadEndsScreen extends StatefulWidget {
  const DeadEndsScreen({super.key});

  @override
  State<DeadEndsScreen> createState() => _DeadEndsScreenState();
}

class _DeadEndsScreenState extends State<DeadEndsScreen> {
  final _query = TextEditingController();
  int _asked = 0;

  @override
  void dispose() {
    _query.dispose();
    super.dispose();
  }

  Future<_Rows> _load(AgoraServices s) async {
    final (items, me) = await (s.agora.deadEnds.search(_query.text.trim()), s.agora.me()).wait;
    return (items: items, me: me.userId);
  }

  Future<void> _write([DeadEnd? d]) async {
    if (await openScreen<Object?>(context, WriteDeadEndScreen(deadEnd: d)) == null || !mounted) return;
    setState(() => _asked++);
    showAgoraSnack(context, 'Saved');
  }

  @override
  Widget build(BuildContext context) {
    final s = AgoraScope.of(context);
    return Scaffold(appBar: AppBar(title: const Text('Dead ends')), body: Column(children: [
      Padding(padding: const EdgeInsets.fromLTRB(16, 12, 16, 4), child: TextField(key: const Key('dead-end-search'),
        controller: _query, textInputAction: TextInputAction.search, onSubmitted: (_) => setState(() => _asked++),
        decoration: const InputDecoration(labelText: 'Has somebody tried it?', prefixIcon: Icon(Icons.search)))),
      Expanded(child: AgoraLoader<_Rows>(key: ValueKey(_asked), load: () => _load(s), builder: (context, d, reload) =>
        ListView(padding: const EdgeInsets.only(bottom: 32), children: [
          Padding(padding: const EdgeInsets.fromLTRB(12, 6, 12, 6), child: FilledButton(key: const Key('new-dead-end'),
            onPressed: _write, child: const Text('Record a dead end'))),
          if (d.items.isEmpty) EmptyNote(title: _query.text.trim().isEmpty ? 'Nothing here yet' : 'Nobody wrote about that',
            text: 'A failed attempt is worth a few lines: it saves somebody else the same weeks.'),
          for (final e in d.items) _tile(context, e, e.authorId == d.me, reload),
        ]))),
    ]));
  }

  Widget _tile(BuildContext context, DeadEnd e, bool mine, Future<void> Function() reload) => Panel(title: e.title, children: [
    Words(e.body),
    Tags([for (final m in e.methods) Tag(m)], label: 'Methods'),
    Quiet([if (mine) 'Yours', e.isPublic ? 'Public' : mine ? 'Only your connections' : 'From a connection',
      agoWords(e.createdAt)].join(' · ')),
    ReportContent('feed:dead_end', e.id, 'this note', mine: mine),
    if (mine) Buttons([
      OutlinedButton(onPressed: () => _write(e), child: Text('Change', semanticsLabel: 'Change ${e.title}')),
      TextButton(onPressed: () async {
        final done = await confirmAndRun(context, title: 'Delete this?', body: 'It is gone for everyone.',
          action: 'Delete', danger: true, run: () => AgoraScope.of(context).agora.deadEnds.delete(e.id));
        if (done) await reload();
      }, child: Text('Delete', semanticsLabel: 'Delete ${e.title}')),
    ]),
  ]);
}

class WriteDeadEndScreen extends StatefulWidget {
  const WriteDeadEndScreen({super.key, this.deadEnd});

  final DeadEnd? deadEnd;

  @override
  State<WriteDeadEndScreen> createState() => _WriteDeadEndScreenState();
}

class _WriteDeadEndScreenState extends State<WriteDeadEndScreen> {
  late final _title = TextEditingController(text: widget.deadEnd?.title);
  late final _body = TextEditingController(text: widget.deadEnd?.body);
  late final _methods = TextEditingController(text: widget.deadEnd?.methods.join(', '));
  late bool _public = widget.deadEnd?.isPublic ?? false;

  @override
  void dispose() {
    _title.dispose();
    _body.dispose();
    _methods.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormPage(title: widget.deadEnd == null ? 'Record a dead end' : 'Change it',
    action: 'Save', busy: 'Saving…',
    dirty: () => _title.text.trim() != (widget.deadEnd?.title ?? '') || _body.text.trim() != (widget.deadEnd?.body ?? ''),
    check: () => _title.text.trim().isEmpty ? 'Say what did not work.' : null,
    run: () => AgoraScope.of(context).agora.deadEnds.save(id: widget.deadEnd?.id, title: _title.text.trim(),
      body: _body.text.trim(), methods: commaList(_methods.text), isPublic: _public),
    children: [
      Field(label: 'What did not work?', controller: _title, maxLength: 300),
      Field(label: 'What you did and what happened', controller: _body, maxLength: 10000, lines: 6),
      Field(label: 'Methods (comma separated)', controller: _methods, maxLength: 400),
      Choice<bool>(label: 'Who can read it', value: _public, options: const {false: 'Only my connections', true: 'Every member'},
        onChanged: (v) => setState(() => _public = v)),
    ]);
}
