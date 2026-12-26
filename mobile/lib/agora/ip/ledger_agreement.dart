import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'api.dart';
import 'files.dart';
import 'models.dart';
import 'proof.dart' show fileName;
import 'registry_forms.dart' show FormScreen;
import 'widgets.dart';

/// One agreement: read it, see what changed, sign it or ask for changes, start a new version, end it.
class AgreementScreen extends StatefulWidget {
  const AgreementScreen({super.key, required this.agreementId});
  final String agreementId;

  @override
  State<AgreementScreen> createState() => _AgreementScreenState();
}

class _AgreementScreenState extends State<AgreementScreen> {
  int? _shown;

  /// The version the member ticked "I read it" for.
  String? _read;

  @override
  Widget build(BuildContext context) => IpGate(module: 'ledger', title: 'Agreement', builder: (context) {
    final api = ipApi(context);
    return Scaffold(appBar: AppBar(title: const Text('Agreement')), body: AgoraLoader<(Json, Json)>(
      load: () async => (await api.agreement(widget.agreementId), await api.agreementTemplate()),
      builder: (context, data, reload) => Body(_content(context, api, data.$1, data.$2, reload))));
  });

  List<Widget> _content(BuildContext context, IpApi api, Json a, Json template, Future<void> Function() reload) {
    final id = widget.agreementId;
    final cur = currentVersion(a);
    final versions = objList(a['versions']);
    final v = versions.firstWhere((x) => x['version'] == _shown, orElse: () => cur);
    final live = !boolean(a['former_member']) && a['status'] != 'ended';
    final people = a['people'];
    String names(Iterable<String> ids) => ids.map((u) => who(people, u)).join(', ');
    final changes = obj(a['membership_changes']);
    final joined = strList(changes['joined']), left = strList(changes['left']);
    final sha = str(cur['content_sha256']);
    final myTurn = boolean(a['my_turn']) && v['version'] == cur['version'];

    Future<void> done(String message) async {
      _shown = null;
      showAgoraSnack(context, message);
      await reload();
    }

    Future<void> reason(String title, String label, String action, Future<Object?> Function(String) f, String message,
        {bool required = false}) async {
      final text = await askText(context, title: title, label: label, action: action, required: required);
      if (text == null || !context.mounted) return;
      if (await act(context, () => f(text))) await done(message);
    }

    return [
      Panel(title: str(a['title']), children: [
        StateLine(agreementState(a), tone: boolean(a['my_turn']) ? Tone.warn : a['status'] == 'active' ? Tone.ok : Tone.quiet,
          glyph: a['status'] == 'ended' ? 'stop' : boolean(a['my_turn']) ? 'write' : 'promise'),
        NextLine(agreementNext(a)),
        if (live && (joined.isNotEmpty || left.isNotEmpty)) NextLine('The group changed since this was written.'
          '${joined.isEmpty ? '' : ' ${names(joined)} joined and ${joined.length == 1 ? 'is' : 'are'} not part of it yet.'}'
          '${left.isEmpty ? '' : ' ${names(left)} left.'}'
          '${cur['status'] == 'active' ? ' Start a new version to include the people who are here now.' : ''}'),
        ButtonRow([
          if (live && cur['status'] == 'draft') ...[
            OutlinedButton(key: const Key('agreement-edit'), child: const Text('Edit the draft'), onPressed: () async {
              await push<void>(context, _Editor(api: api, agreement: a, version: cur, template: template));
              _shown = null;
              await reload();
            }),
            FilledButton(key: const Key('agreement-propose'), child: const Text('Ask everyone to sign'), onPressed: () async {
              if (await confirmAndRun(context, title: 'Ask everyone to sign?', action: 'Ask everyone',
                  body: 'The text is locked until someone asks for changes.', run: () => api.propose(id))) {
                await reload();
              }
            }),
          ],
          if (live && cur['status'] == 'proposed' && !boolean(a['my_turn'])) OutlinedButton(key: const Key('agreement-recall'),
            child: const Text('Take it back to change it'), onPressed: () => reason('Back to draft', 'What should change?',
              'Back to draft', (r) => api.withdrawAgreement(id, r), 'Back to draft')),
          if (live && cur['status'] == 'active') OutlinedButton(key: const Key('agreement-amend'),
            child: const Text('Start a new version'), onPressed: () => reason('New version', 'What changes, in one line',
              'Start', (r) => api.amend(id, r), 'New version started')),
          OutlinedButton(key: const Key('agreement-copy'), child: const Text('Share a copy'), onPressed: () => act(context, () async {
            final d = await api.agreementDocument(id, integer(v['version']));
            await ipFiles.shareText(fileName(str(a['title']), '-v${v['version']}.txt'), str(d['content']));
          })),
        ]),
      ]),
      if (versions.length > 1) PickTile(label: 'Version shown', value: '${v['version']}', options: {
          for (final x in versions.reversed) '${x['version']}': 'Version ${x['version']}: ${switch (x['status']) {
            'active' => 'in force', 'proposed' => 'waiting for signatures', 'draft' => 'draft', _ => 'replaced' }}'},
        onChanged: (x) => setState(() => _shown = int.parse(x))),
      Panel(title: 'The text of version ${v['version']}', children: [
        if (str(v['change_note']).isNotEmpty) small(context, 'What changes: ${v['change_note']}'),
        ..._text(context, people, v, template),
      ]),
      if (myTurn) Panel(title: 'Your signature', children: [
        CheckboxListTile(key: const Key('agreement-read'), contentPadding: EdgeInsets.zero,
          controlAffinity: ListTileControlAffinity.leading, title: Text('I read version ${v['version']} and agree to it'),
          value: _read == sha, onChanged: (x) => setState(() => _read = x == true ? sha : null)),
        small(context, 'You sign exactly the text shown on this page. If anyone changes a word, your signature is not '
          'carried over.'),
        ButtonRow([
          FilledButton(key: const Key('agreement-sign'), onPressed: _read != sha ? null : () async {
            if (await act(context, () => api.sign(id, integer(cur['version']), sha))) await done('Signed');
          }, child: const Text('Sign')),
          OutlinedButton(key: const Key('agreement-changes'), child: const Text('Ask for changes'), onPressed: () => reason(
            'Ask for changes', 'What should change?', 'Send back', (r) => api.withdrawAgreement(id, r),
            'Sent back as a draft', required: true)),
        ]),
      ]),
      if (v['status'] != 'draft') Panel(title: 'Signatures', children: [
        for (final p in strList(v['parties'])) ...[
          Text(who(people, p)),
          if (objList(v['signatures']).any((s) => s['user_id'] == p))
            StateLine('Signed ${day(objList(v['signatures']).firstWhere((s) => s['user_id'] == p)['signed_at'])}',
              tone: Tone.ok, glyph: 'done')
          else const StateLine('Not yet', tone: Tone.quiet, glyph: 'wait'),
        ],
        if (v['seal_id'] != null) small(context, 'The signed text and the signatures are sealed together, so a later '
          'change would show.'),
      ]),
      if (versions.length > 1) ButtonRow([Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: OutlinedButton(
        key: const Key('agreement-compare'), child: const Text('What changed'), onPressed: () => push<void>(context,
          _Compare(api: api, agreement: a))))]),
      if (boolean(a['can_end'])) Panel(title: 'End this agreement', children: [
        small(context, 'Anyone who is part of it may end it. Everyone is told. The signed versions stay readable.'),
        ButtonRow([OutlinedButton(key: const Key('agreement-end'), child: const Text('End it'), onPressed: () => reason(
          'End for everyone?', 'Reason (the others see it)', 'End for everyone', (r) => api.endAgreement(id, r),
          'Agreement ended'))]),
      ]),
      padded(ReportContent('ledger:agreement', id, 'this agreement')),
      padded(small(context, str(a['disclaimer']))),
    ];
  }

  List<Widget> _text(BuildContext context, Object? people, Json v, Json template) {
    final sections = obj(v['sections']);
    final order = strList(template['order']);
    final keys = [...order.where(sections.containsKey), ...sections.keys.where((k) => !order.contains(k)).toList()..sort()];
    final authors = strList(v['authorship_order']);
    return [
      for (final k in keys) ...[
        const SizedBox(height: 10),
        Semantics(header: true, child: Text(str(obj(template['labels'])[k], k.replaceFirst('x_', '')),
          style: Theme.of(context).textTheme.titleSmall)),
        Text(str(sections[k])),
        if (sections[k] == obj(template['sections'])[k] && v['status'] == 'draft') small(context, 'Not filled in yet.'),
      ],
      if (authors.isNotEmpty) ...[
        const SizedBox(height: 10),
        Semantics(header: true, child: Text('Order of authors', style: Theme.of(context).textTheme.titleSmall)),
        for (final (i, u) in authors.indexed) Text('${i + 1}. ${who(people, u)}'),
      ],
    ];
  }
}

class _Compare extends StatefulWidget {
  const _Compare({required this.api, required this.agreement});
  final IpApi api;
  final Json agreement;

  @override
  State<_Compare> createState() => _CompareState();
}

class _CompareState extends State<_Compare> {
  late final _numbers = [for (final v in objList(widget.agreement['versions'])) integer(v['version'])];
  late int _from = () {
    final active = widget.agreement['active_version'];
    return active != null && active != _numbers.last ? integer(active) : _numbers[_numbers.length - 2];
  }();
  late int _to = _numbers.last;

  @override
  Widget build(BuildContext context) {
    final options = {for (final n in _numbers) '$n': 'Version $n'};
    return Scaffold(appBar: AppBar(title: const Text('What changed')), body: Column(children: [
      PickTile(label: 'From', value: '$_from', options: options, onChanged: (v) => setState(() => _from = int.parse(v))),
      PickTile(label: 'To', value: '$_to', options: options, onChanged: (v) => setState(() => _to = int.parse(v))),
      Expanded(child: AgoraLoader<Json>(key: ValueKey('$_from $_to'),
        load: () => widget.api.diff(str(widget.agreement['id']), _from, _to),
        builder: (context, d, _) {
          final colors = Theme.of(context).colorScheme;
          final order = obj(d['authorship_order']), parties = obj(d['parties']);
          String names(Object? ids) => strList(ids).map((u) => who(d['people'], u)).join(', ');
          return Body([
            if (!boolean(d['changed'])) padded(const Text('These two versions say the same.')),
            for (final s in objList(d['sections'])) Panel(title: str(s['label']), children: [
              for (final l in objList(s['lines'])) Text(
                '${l['op'] == 'added' ? 'Added: ' : l['op'] == 'removed' ? 'Removed: ' : ''}${str(l['text'])}',
                style: l['op'] == 'added' ? TextStyle(color: colors.primary, fontWeight: FontWeight.w600)
                  : l['op'] == 'removed' ? TextStyle(color: colors.error, decoration: TextDecoration.lineThrough) : null),
            ]),
            if (boolean(order['changed'])) padded(Text('Order of authors: was ${names(order['from']).isEmpty ? 'none'
              : names(order['from'])}, now ${names(order['to']).isEmpty ? 'none' : names(order['to'])}')),
            if (strList(parties['joined']).isNotEmpty) padded(Text('New in the agreement: ${names(parties['joined'])}')),
            if (strList(parties['left']).isNotEmpty) padded(Text('No longer part of it: ${names(parties['left'])}')),
          ]);
        })),
    ]));
  }
}

/// Writing a draft. Saving is refused when someone else changed the draft in the meantime.
class _Editor extends StatefulWidget {
  const _Editor({required this.api, required this.agreement, required this.version, required this.template});
  final IpApi api;
  final Json agreement, version, template;

  @override
  State<_Editor> createState() => _EditorState();
}

class _EditorState extends State<_Editor> {
  late final _title = TextEditingController(text: str(widget.agreement['title']));
  late final _note = TextEditingController(text: str(widget.version['change_note']));
  late final Map<String, TextEditingController> _parts = {for (final e in obj(widget.version['sections']).entries)
    e.key: TextEditingController(text: e.value == ' ' ? '' : str(e.value))};
  late final List<String> _order = strList(widget.version['authorship_order']);
  /// Own parts the member removed (sent as empty text, which drops them on the server).
  final _removed = <String>{};

  @override
  void dispose() {
    for (final c in [_title, _note, ..._parts.values]) {
      c.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final t = widget.template;
    final people = obj(widget.agreement['people']);
    final gone = strList(obj(widget.agreement['membership_changes'])['left']);
    final standard = strList(t['order']);
    final own = [for (final k in _parts.keys) if (k.startsWith('x_') && !_removed.contains(k)) k]..sort();
    final max = integer(t['max_section_length']);
    final before = obj(widget.version['sections']);
    return FormScreen(title: 'Edit the draft', action: 'Save draft', submit: () async {
      await widget.api.editAgreement(str(widget.agreement['id']), {
        'title': _title.text.trim().isEmpty ? str(widget.agreement['title']) : _title.text.trim(),
        'sections': {for (final e in _parts.entries) e.key: _removed.contains(e.key) ? ''
          : e.value.text.isEmpty && e.key.startsWith('x_') ? ' ' : e.value.text},
        'authorship_order': _order, 'change_note': _note.text, 'base_sha256': str(widget.version['content_sha256'])});
      return null;
    }, children: (context, changed) => [
      padded(TextField(controller: _title, maxLength: 200, decoration: const InputDecoration(labelText: 'Name'))),
      for (final k in [...standard.where(_parts.containsKey), ...own]) ...[
        padded(TextField(key: Key('section-$k'), controller: _parts[k], minLines: 3, maxLines: 10,
          maxLength: max > 0 ? max : null,
          decoration: InputDecoration(labelText: str(obj(t['labels'])[k], k.replaceFirst('x_', '')), alignLabelWithHint: true))),
        if (k.startsWith('x_')) padded(Align(alignment: AlignmentDirectional.centerStart, child: TextButton(
          onPressed: () {
            if (before.containsKey(k)) { _removed.add(k); } else { _parts.remove(k)?.dispose(); }
            changed();
          }, child: Text('Remove the part ${k.substring(2)}')))),
      ],
      if (own.length < integer(t['max_extra_sections'])) padded(Align(alignment: AlignmentDirectional.centerStart,
        child: TextButton.icon(icon: const Icon(Icons.add_rounded), label: const Text('Add another part'), onPressed: () async {
          final name = await askText(context, title: 'Another part', label: 'For example: money, or travel', action: 'Add',
            required: true, maxLength: 78);
          if (name == null) return;
          final k = 'x_$name';
          _removed.remove(k);
          _parts[k] ??= TextEditingController();
          changed();
        }))),
      const SectionTitle('Order of authors (optional)'),
      for (final (i, u) in _order.indexed) ListTile(title: Text('${i + 1}. ${who(people, u)}'),
        trailing: Row(mainAxisSize: MainAxisSize.min, children: [
          IconButton(tooltip: 'Move ${who(people, u)} up', icon: const Icon(Icons.arrow_upward_rounded), onPressed: i == 0 ? null : () {
            _order.removeAt(i); _order.insert(i - 1, u); changed();
          }),
          IconButton(tooltip: 'Remove ${who(people, u)} from the order', icon: const Icon(Icons.close_rounded),
            onPressed: () { _order.remove(u); changed(); }),
        ])),
      padded(Wrap(spacing: 8, runSpacing: 8, children: [
        for (final u in people.keys) if (!_order.contains(u) && !gone.contains(u)) OutlinedButton(
          onPressed: () { _order.add(u); changed(); }, child: Text('Add ${who(people, u)}'))])),
      if (integer(widget.version['version']) > 1) padded(TextField(controller: _note, maxLength: 300,
        decoration: const InputDecoration(labelText: 'What changes, in one line'))),
    ]);
  }
}
