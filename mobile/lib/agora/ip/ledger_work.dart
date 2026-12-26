import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'api.dart';
import 'models.dart';
import 'registry_forms.dart' show FormScreen;
import 'widgets.dart';

class WorkTab extends StatefulWidget {
  const WorkTab({super.key, required this.groupId});
  final String groupId;

  @override
  State<WorkTab> createState() => _WorkTabState();
}

class _WorkTabState extends State<WorkTab> {
  int _version = 0;
  String _subject = '';

  @override
  Widget build(BuildContext context) {
    final api = ipApi(context);
    return AgoraLoader<(List<Json>, List<Json>)>(key: ValueKey('$_version $_subject'),
      load: () async => (await api.subjects(widget.groupId),
        await api.contributions(widget.groupId, subjectId: _subject.isEmpty ? null : _subject)),
      builder: (context, data, reload) {
        final (subjects, entries) = data;
        Future<void> form([Json? fixes]) async {
          await push<void>(context, WorkForm(api: api, groupId: widget.groupId, subjects: subjects, fixes: fixes));
          if (mounted) setState(() => _version++);
        }
        return Body([
          padded(Align(alignment: AlignmentDirectional.centerStart,
            child: FilledButton(key: const Key('add-work'), onPressed: form, child: const Text('Add work')))),
          if (subjects.isNotEmpty) Panel(title: 'Summary', children: [
            for (final s in subjects) Fact(str(s['label']), [
              '${integer(s['entries'])} ${integer(s['entries']) == 1 ? 'entry' : 'entries'}',
              if (integer(s['unconfirmed']) > 0) '${integer(s['unconfirmed'])} not confirmed yet',
              if (integer(s['disputed']) > 0) '${integer(s['disputed'])} with an objection',
            ].join(', ')),
          ]),
          if (subjects.length > 1) PickTile(label: 'Project or paper', value: _subject,
            options: {'': 'All projects', for (final s in subjects) str(s['subject_id']): str(s['label'])},
            onChanged: (v) => setState(() => _subject = v)),
          if (entries.isEmpty) padded(const Text('Nothing logged yet. Write down who did what while you still remember. It '
            'makes author lists much easier later.')),
          for (final x in entries) _Entry(api: api, entry: x, onChange: reload, onFix: () => form(x)),
        ]);
      });
  }
}

class _Entry extends StatelessWidget {
  const _Entry({required this.api, required this.entry, required this.onChange, required this.onFix});
  final IpApi api;
  final Json entry;
  final Future<void> Function() onChange;
  final VoidCallback onFix;

  Widget _state(Json x, List<Json> reviews) {
    if (boolean(x['retracted'])) return const StateLine('Taken back', tone: Tone.quiet, glyph: 'withdraw');
    if (x['status'] == 'superseded') return const StateLine('Replaced by a correction', tone: Tone.quiet, glyph: 'edition');
    if (x['status'] == 'disputed') return const StateLine('Someone objects', tone: Tone.bad, glyph: 'dispute');
    if (x['status'] == 'confirmed') {
      return StateLine('Confirmed by ${[for (final r in reviews) if (r['verdict'] == 'confirm') str(r['name'])].join(', ')}',
        tone: Tone.ok, glyph: 'done');
    }
    return const StateLine('Nobody has confirmed it yet', tone: Tone.quiet, glyph: 'wait');
  }

  @override
  Widget build(BuildContext context) {
    final x = entry;
    final id = str(x['id']);
    final mine = boolean(x['mine']);
    final live = !boolean(x['retracted']) && x['status'] != 'superseded';
    final reviews = objList(x['reviews']);
    Future<void> run(Future<Object?> Function() f, String done) async {
      if (await act(context, f, done: done)) await onChange();
    }
    return Panel(title: str(x['description']).isEmpty ? workKinds[x['kind']] : str(x['description']), children: [
      Text('${mine ? 'You' : str(x['name'])} · ${workKinds[x['kind']] ?? x['kind']} · ${str(x['subject_id'])} · ${day(x['date'])}'
        '${strList(x['hashes']).isEmpty ? '' : ' · file recorded'}'),
      for (final l in strList(x['links'])) SelectableText(l, minLines: 1),
      _state(x, reviews),
      if (x['status'] == 'disputed') for (final r in reviews.where((r) => r['verdict'] == 'dispute'))
        Text('${r['name']}: ${str(r['note']).isEmpty ? 'No reason given.' : r['note']}'),
      if (x['status'] == 'disputed' && live) small(context, mine
        ? 'Correct the entry, or talk with them. It does not count for credit until this is settled.'
        : 'It does not count for credit until this is settled.'),
      if (live) ButtonRow([
        if (!mine && x['my_verdict'] != 'confirm') FilledButton(key: Key('confirm-$id'),
          onPressed: () => run(() => api.review(id, 'confirm'), 'Confirmed'), child: const Text('Confirm')),
        if (!mine && x['my_verdict'] != 'dispute') OutlinedButton(key: Key('dispute-$id'), child: const Text('Object'),
          onPressed: () async {
            final why = await askText(context, title: 'Object', label: 'What is not right?', action: 'Object', required: true);
            if (why != null && context.mounted) await run(() => api.review(id, 'dispute', why), 'Objection saved');
          }),
        if (mine) OutlinedButton(key: Key('fix-$id'), onPressed: onFix, child: const Text('Correct')),
        if (mine) OutlinedButton(key: Key('retract-$id'), child: const Text('Take back'), onPressed: () async {
          if (await confirmAndRun(context, title: 'Take it back?', body: 'It stays visible as taken back.',
              action: 'Take back', run: () => api.retract(id))) {
            await onChange();
          }
        }),
      ]),
      ReportContent('ledger:contribution', id, 'this entry', mine: mine),
    ]);
  }
}

/// Log work, or correct an earlier entry ([fixes]).
class WorkForm extends StatefulWidget {
  const WorkForm({super.key, required this.api, required this.groupId, required this.subjects, this.fixes});
  final IpApi api;
  final String groupId;
  final List<Json> subjects;
  final Json? fixes;

  @override
  State<WorkForm> createState() => _WorkFormState();
}

class _WorkFormState extends State<WorkForm> {
  static const _new = '\u0000new';
  late final _fix = widget.fixes;
  late String _subject = _fix != null ? str(_fix['subject_id'])
    : widget.subjects.isEmpty ? _new : str(widget.subjects.first['subject_id']);
  late String _kind = str(_fix?['kind'], 'code');
  late final _name = TextEditingController();
  late final _text = TextEditingController(text: str(_fix?['description']));
  late final _links = TextEditingController(text: strList(_fix?['links']).join('\n'));
  late DateTime? _date = date(_fix?['date']);
  late final Set<String> _roles = {...strList(_fix?['credit_roles'])};
  HashedFile? _file;
  Json _mapping = const {};

  @override
  void initState() {
    super.initState();
    widget.api.creditMapping(widget.groupId).then((m) {
      if (mounted) setState(() => _mapping = m);
    }).catchError((Object _) {});  // the usual roles apply
  }

  @override
  void dispose() {
    _file?.file.discard();
    for (final c in [_name, _text, _links]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<String?> _submit() async {
    final subject = (_subject == _new ? _name.text : _subject).trim();
    if (subject.isEmpty) return 'Name the project or paper.';
    if (_text.text.trim().isEmpty) return 'Say in a sentence what was done.';
    await widget.api.logWork({'group_id': widget.groupId, 'subject_id': subject, 'kind': _kind,
      'description': _text.text.trim(), 'links': _links.text.split(RegExp(r'\s+')).where((x) => x.isNotEmpty).toList(),
      'hashes': _file != null ? [_file!.sha256] : strList(_fix?['hashes']),
      if (_date != null) 'date': dayText(_date), if (_fix != null) 'corrects_id': str(_fix['id']),
      'credit_roles': _roles.toList()});
    if (mounted) showAgoraSnack(context, _fix != null ? 'Corrected' : 'Added to the ledger');
    return null;
  }

  @override
  Widget build(BuildContext context) {
    final usual = strList(obj(_mapping['mapping'])[_kind]).join(', ');
    return FormScreen(title: _fix != null ? 'Correct your entry' : 'Add work',
      action: _fix != null ? 'Save correction' : 'Add to the ledger', submit: _submit, children: (context, changed) => [
        if (_fix == null) PickTile(label: 'Project or paper', value: _subject,
          options: {for (final s in widget.subjects) str(s['subject_id']): str(s['label']), _new: 'Something new…'},
          onChanged: (v) { _subject = v; changed(); }),
        if (_fix == null && _subject == _new) padded(TextField(key: const Key('work-name'), controller: _name, maxLength: 120,
          decoration: const InputDecoration(labelText: 'Its name'))),
        PickTile(label: 'Kind of work', value: _kind, options: workKinds, onChanged: (v) { _kind = v; changed(); }),
        padded(TextField(key: const Key('work-text'), controller: _text, minLines: 2, maxLines: 6, maxLength: 4000,
          decoration: const InputDecoration(labelText: 'What did you do?'))),
        ListTile(leading: const Icon(Icons.event_rounded), title: const Text('When (optional)'),
          subtitle: Text(_date == null ? 'Today' : dayText(_date)), onTap: () async {
            final now = DateTime.now();
            final d = await showDatePicker(context: context, initialDate: _date ?? now, firstDate: DateTime(now.year - 30),
              lastDate: now);
            if (d != null) { _date = d; changed(); }
          }),
        padded(TextField(controller: _links, minLines: 2, maxLines: 4, autocorrect: false, decoration: const InputDecoration(
          labelText: 'Links (optional)', helperText: 'One per line: a commit, a document, a dataset.', helperMaxLines: 3))),
        FilePick(label: 'a file (optional)', value: _file, onChanged: (f) { _file = f; changed(); }),
        if (_mapping.isNotEmpty) ExpansionTile(title: const Text('Credit roles'), children: [
          padded(small(context, 'Leave all empty to use the usual roles for this kind of work: ${usual.isEmpty ? 'none' : usual}.')),
          for (final r in strList(_mapping['roles'])) CheckboxListTile(title: Text(r), value: _roles.contains(r),
            controlAffinity: ListTileControlAffinity.leading,
            onChanged: (v) { v == true ? _roles.add(r) : _roles.remove(r); changed(); }),
        ]),
        padded(small(context, _fix != null ? 'The old entry stays visible as replaced. Confirmations start again.'
          : 'Everyone in the group sees it. The others can confirm it or object.')),
      ]);
  }
}
