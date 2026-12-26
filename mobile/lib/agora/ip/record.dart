import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'api.dart';
import 'files.dart';
import 'models.dart';
import 'proof.dart' show fileName;
import 'registry_forms.dart';
import 'widgets.dart';

/// One record of the IP registry.
class RecordScreen extends StatelessWidget {
  const RecordScreen({super.key, required this.recordId});
  final String recordId;

  @override
  Widget build(BuildContext context) => IpGate(module: 'ipregistry', title: 'Record', builder: (context) {
    final api = ipApi(context);
    return Scaffold(appBar: AppBar(title: const Text('Record')), body: AgoraLoader<(Json, Json)>(
      load: () async => (await api.record(recordId), await api.ipSettings()),
      builder: (context, data, reload) => Body(_content(context, api, data.$1, data.$2, reload))));
  });

  List<Widget> _content(BuildContext context, IpApi api, Json r, Json settings, Future<void> Function() reload) {
    final mine = boolean(r['is_owner']);
    final title = str(r['title']);
    final stamp = obj(r['timestamp']);
    final contributors = objList(r['contributors']);
    final waiting = integer(r['waiting_contributors']);
    final ledger = objList(r['ledger_contributions']);
    final versions = objList(r['versions']);
    final warning = str(settings['disclosure_warning']);
    Future<void> open(Widget w) async {
      if (await push<bool>(context, w) == true) await reload();
    }
    return [
      if (boolean(r['my_answer_needed'])) Panel(title: 'Your answer', children: [
        NextLine('${str(r['owner_name'])} says you worked on this. If that is right, confirm it. If not, take your name '
          'off. Others do not see your name here until you confirm.'),
        ButtonRow([
          FilledButton(key: const Key('record-confirm'), child: const Text('Yes, that was me'), onPressed: () async {
            if (await act(context, () => api.confirmRecord(recordId), done: 'Confirmed')) await reload();
          }),
          OutlinedButton(key: const Key('record-leave'), child: const Text('Take my name off'), onPressed: () async {
            if (await confirmAndRun(context, title: 'Take your name off this record?', action: 'Take it off',
                danger: true, run: () => api.leaveRecord(recordId)) && context.mounted) {
              Navigator.pop(context);
            }
          }),
        ]),
      ]),
      Panel(title: title, children: [
        if (str(r['description']).isNotEmpty) Padding(padding: const EdgeInsets.only(bottom: 8), child: Text(str(r['description']))),
        Fact('Kind', itemLabels[r['kind']] ?? str(r['kind'])),
        Fact('Registered by', mine ? 'You' : str(r['owner_name'])),
        if (r['timestamp'] != null) Fact('File sealed',
          '${day(stamp['at'])}${integer(r['version']) > 1 ? ' (version ${r['version']})' : ''}'),
        Fact('Terms', '${licenceName(r['license'])}${r['license'] == 'custom' && r['license_text'] != null ? '\n${r['license_text']}' : ''}'),
        if (mine) Fact('Who can see it', '${visibilityLabels[r['visibility']] ?? r['visibility']}'
          '${boolean(r['patent_safe']) ? '. Patent-safe mode is on' : ''}'),
        ButtonRow([
          if (mine) ...[
            OutlinedButton(key: const Key('record-version'), child: const Text('Add a new version'), onPressed: () => open(
              NewVersionScreen(hint: 'The earlier version and its time stay on the page.',
                add: (sha, note) => api.addRecordVersion(recordId, sha, note)))),
            OutlinedButton(key: const Key('record-edit'), child: const Text('Edit'),
              onPressed: () => open(_EditRecord(api: api, record: r, warning: warning, licences: obj(settings['licenses'])))),
            OutlinedButton(key: const Key('record-see'), child: const Text('Who can see it'),
              onPressed: () => open(VisibilityScreenFor(was: str(r['visibility']), groupId: strOrNull(r['group_id']),
                warning: warning, save: (v) => api.setRecordVisibility(recordId, {'visibility': v.visibility,
                  'group_id': v.visibility == 'group' ? v.groupId : null,
                  if (v.visibility == 'public' && r['visibility'] != 'public') 'acknowledge_disclosure': v.understood})))),
          ],
          if (boolean(r['can_export'])) OutlinedButton(key: const Key('record-export'),
            child: const Text('Share the record with its proof'), onPressed: () => act(context, () async {
              await ipFiles.shareJson(fileName(title, '-record.json'), await api.exportRecord(recordId));
            })),
        ]),
      ]),
      if (contributors.isNotEmpty || waiting > 0) Panel(title: 'Who worked on it', children: [
        for (final c in contributors) ...[
          Text('${str(c['display_name'])}${strList(c['roles']).isEmpty ? '' : ' · ${strList(c['roles']).join(', ')}'}'),
          personState(str(c['state'])),
        ],
        if (!boolean(r['can_export']) && waiting > 0) small(context,
          '$waiting more ${waiting == 1 ? 'person has' : 'people have'} been named and not confirmed yet.'),
      ]),
      if (ledger.isNotEmpty) Panel(title: 'Logged work', children: [
        small(context, "From the group's contribution ledger. Only people in that group see it here."),
        for (final x in ledger) Text('${str(x['description'], 'Work')} · ${day(x['date'])}'
          '${x['status'] == 'confirmed' ? ' · confirmed' : ''}'),
      ]),
      if (versions.length > 1) Versions(versions),
      if (boolean(settings['titles_enabled'])) TrailPanel(key: ValueKey('${r['version']}'), itemId: recordId,
        canExport: boolean(r['can_export']), onExport: () => act(context, () async {
          await ipFiles.shareJson(fileName(title, '-timeline.json'), await api.exportTrail(recordId));
        })),
      padded(ReportContent('ipregistry:record', recordId, 'this record', mine: mine)),
      if (mine) Panel(title: 'Delete this record', children: [
        small(context, "The page goes for everyone. The bare fingerprint stays in Agora's log, without your name. Share "
          'the record first if you may need it.'),
        ButtonRow([OutlinedButton(key: const Key('record-delete'), child: const Text('Delete'), onPressed: () async {
          if (await confirmAndRun(context, title: 'Delete this record?', body: 'This cannot be undone.',
              action: 'Delete for good', danger: true, run: () => api.deleteRecord(recordId)) && context.mounted) {
            Navigator.pop(context);
          }
        })]),
      ]),
      padded(small(context, str(r['statement']))),
    ];
  }
}

/// Change who can see a record or a title. [save] sends it; [fixedGroup] is for titles (see [VisibilityField]).
class VisibilityScreenFor extends StatefulWidget {
  const VisibilityScreenFor({super.key, required this.was, required this.warning, required this.save, this.groupId,
    this.fixedGroup});

  final String was, warning;
  final String? groupId, fixedGroup;
  final Future<Object?> Function(VisibilityChoice v) save;

  @override
  State<VisibilityScreenFor> createState() => _VisibilityScreenForState();
}

class _VisibilityScreenForState extends State<VisibilityScreenFor> {
  late final _v = VisibilityChoice(visibility: widget.was, groupId: widget.groupId ?? '');

  @override
  Widget build(BuildContext context) => FormScreen(title: 'Who can see it', action: 'Save',
    submit: () async {
      final bad = _v.problem(widget.was);
      if (bad != null) return bad;
      await widget.save(_v);
      return null;
    },
    children: (context, changed) => [
      VisibilityField(value: _v, warning: widget.warning, was: widget.was, fixedGroup: widget.fixedGroup, onChanged: changed),
      if (widget.was == 'public' && _v.visibility != 'public') padded(small(context,
        'People may already have seen or copied it. Hiding it now does not undo that it was published.')),
    ]);
}

class _EditRecord extends StatefulWidget {
  const _EditRecord({required this.api, required this.record, required this.licences, required this.warning});
  final IpApi api;
  final Json record, licences;
  final String warning;

  @override
  State<_EditRecord> createState() => _EditRecordState();
}

class _EditRecordState extends State<_EditRecord> {
  late final _title = TextEditingController(text: str(widget.record['title']));
  late final _about = TextEditingController(text: str(widget.record['description']));
  late final _custom = TextEditingController(text: str(widget.record['license_text']));
  late String _licence = str(widget.record['license']);
  late bool _safe = boolean(widget.record['patent_safe']);
  late List<Named> _who = [for (final c in objList(widget.record['contributors'])) Named(id: strOrNull(c['user_id']),
    name: str(c['display_name']), roles: strList(c['roles']).join(', '))];

  bool _understood = false;

  @override
  void initState() {
    super.initState();
    _custom.addListener(() => setState(() {}));  // the licence box has no callback of its own
  }

  /// New words on a public record are published: the same question as when it first went public.
  bool get _newWords => widget.record['visibility'] == 'public' && (_title.text.trim() != str(widget.record['title'])
    || _about.text != str(widget.record['description'])
    || (_licence == 'custom' ? _custom.text : '') != str(widget.record['license_text']));

  @override
  void dispose() {
    for (final c in [_title, _about, _custom]) {
      c.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormScreen(title: 'Edit this record', action: 'Save',
    submit: () async {
      if (_title.text.trim().isEmpty) return 'Give it a name.';
      if (_licence == 'custom' && _custom.text.trim().isEmpty) return 'Write your terms.';
      final words = _newWords;
      if (words && !_understood) return 'Read the note about patents and tick the box first.';
      await widget.api.editRecord(str(widget.record['id']), {'title': _title.text.trim(), 'description': _about.text,
        'license': _licence, 'license_text': _licence == 'custom' ? _custom.text : null,
        'contributors': [for (final w in _who) w.toJson()], 'patent_safe': _safe,
        if (words) 'acknowledge_disclosure': _understood});
      return null;
    },
    children: (context, changed) => [
      padded(TextField(controller: _title, maxLength: 300, onChanged: (_) => changed(),
        decoration: const InputDecoration(labelText: 'Name'))),
      padded(TextField(controller: _about, minLines: 2, maxLines: 6, maxLength: 20000, onChanged: (_) => changed(),
        decoration: InputDecoration(labelText: 'Description',
          helperText: widget.record['visibility'] == 'public' ? 'Everyone can read this.' : null))),
      ContributorsField(value: _who, meId: strOrNull(widget.record['owner_id']), onChanged: (v) { _who = v; changed(); }),
      LicenceField(value: _licence, options: widget.licences, custom: _custom, onChanged: (v) { _licence = v; changed(); }),
      if (_licence != widget.record['license']) padded(small(context,
        'New terms count from now on. What people already received under the old ones usually stays under those.')),
      SwitchListTile(title: const Text('Patent-safe mode'), value: _safe,
        subtitle: const Text('Ask again every time before this becomes public.'),
        onChanged: (v) { _safe = v; changed(); }),
      if (_newWords) PublishWarning(warning: widget.warning, understood: _understood,
        onChanged: (v) { _understood = v; changed(); }),
    ]);
}
