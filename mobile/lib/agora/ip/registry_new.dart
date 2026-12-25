import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'api.dart';
import 'files.dart';
import 'models.dart';
import 'proof.dart';
import 'record.dart';
import 'registry_forms.dart';
import 'title_page.dart';
import 'widgets.dart';

/// Register a record, or a title with shares.
class NewItemScreen extends StatelessWidget {
  const NewItemScreen({super.key});

  @override
  Widget build(BuildContext context) => IpGate(module: 'ipregistry', title: 'Register something', builder: (context) {
    final api = ipApi(context);
    return Scaffold(appBar: AppBar(title: const Text('Register something')),
      body: AgoraLoader<(Json, Person, Json)>(
        load: () async {
          final settings = await api.ipSettings();
          final catalogue = boolean(settings['titles_enabled']) ? await api.licences() : <String, Object?>{};
          return (settings, await api.me(), catalogue);
        },
        builder: (context, data, _) => _NewItem(settings: data.$1, me: data.$2, catalogue: data.$3)));
  });
}

class _NewItem extends StatefulWidget {
  const _NewItem({required this.settings, required this.me, required this.catalogue});
  final Json settings, catalogue;
  final Person me;

  @override
  State<_NewItem> createState() => _NewItemState();
}

class _NewItemState extends State<_NewItem> {
  String _type = 'record', _kind = 'dataset', _titleKind = 'dataset', _licence = 'CC-BY-4.0';
  HashedFile? _file;
  final _idea = TextEditingController(), _name = TextEditingController(), _about = TextEditingController(),
    _custom = TextEditingController();
  List<Named> _who = [];
  late List<ShareRow> _shares = [ShareRow(id: widget.me.id, name: 'You', percent: '100')];
  List<Person> _helpers = [];
  bool _safe = false, _busy = false;
  final _seen = VisibilityChoice();
  Map<String, String> _work = const {};
  String _workId = '';
  String? _problem;

  @override
  void dispose() {
    _file?.file.discard();
    for (final c in [_idea, _name, _about, _custom]) {
      c.dispose();
    }
    super.dispose();
  }

  bool get _isTitle => _type == 'title';
  bool get _asText => !_isTitle && _kind == 'idea' && _file == null;

  /// Logged work of the chosen group can be linked as evidence (only when the ledger is on).
  Future<void> _loadWork() async {
    final group = _seen.groupId;
    _workId = '';
    _work = const {};
    if (group.isEmpty || !mounted || !ipFeatureOn(context, 'ledger')) return;
    try {
      final rows = await ipApi(context).subjects(group);
      if (mounted && group == _seen.groupId) {
        setState(() => _work = {for (final x in rows) str(x['subject_id']): str(x['label'])});
      }
    } catch (_) {
      // Optional: registering works without it.
    }
  }

  String _lastGroup = '';

  void _seenChanged() {
    setState(() => _problem = null);
    if (_seen.groupId != _lastGroup) {
      _lastGroup = _seen.groupId;
      _loadWork();
    }
  }

  Future<void> _submit() async {
    final sha = _file?.sha256 ?? (_asText && _idea.text.trim().isNotEmpty ? textSha256(_idea.text) : null);
    final bad = _name.text.trim().isEmpty ? 'Give it a name.'
      : sha == null ? (_asText ? 'Write down the idea, or choose a file that describes it.' : 'Choose the file.')
      : _seen.problem() ?? (_isTitle ? shareProblem(_shares)
        : _licence == 'custom' && _custom.text.trim().isEmpty ? 'Write your terms.' : null);
    setState(() => _problem = bad);
    if (bad != null || sha == null) return;
    final api = ipApi(context);
    final group = _seen.visibility == 'group' ? _seen.groupId : null;
    final common = <String, Object?>{'title': _name.text.trim(), 'sha256': sha, 'visibility': _seen.visibility,
      'group_id': group, 'patent_safe': _safe,
      if (_seen.visibility == 'public') 'acknowledge_disclosure': _seen.understood};
    final work = _seen.visibility == 'group' && _workId.isNotEmpty ? _workId : null;
    setState(() => _busy = true);
    Widget? next;
    final ok = await act(context, () async {
      if (_isTitle) {
        final t = await api.createTitle({...common, 'item_kind': _titleKind, 'owners': [for (final r in _shares) r.toJson()],
          'contributor_ids': [for (final p in _helpers) p.id], 'ownership_basis': _about.text,
          'ledger_subject_id': ?work});
        next = TitleScreen(titleId: str(t['id']));
      } else {
        final r = await api.createRecord({...common, 'kind': _kind, 'description': _about.text, 'license': _licence,
          'license_text': _licence == 'custom' ? _custom.text : null, 'contributors': [for (final w in _who) w.toJson()],
          if (work != null) 'ledger_subject_kind': 'project', 'ledger_subject_id': ?work});
        next = RecordScreen(recordId: str(r['id']));
      }
    }, done: 'Registered');
    if (!mounted) return;
    setState(() => _busy = false);
    if (ok) await Navigator.of(context).pushReplacement(MaterialPageRoute<void>(builder: (_) => next!));
  }

  @override
  Widget build(BuildContext context) {
    final titles = boolean(widget.settings['titles_enabled']);
    final names = obj(widget.settings['licenses']);
    final options = <String, Object?>{for (final e in names.entries) e.key: widget.catalogue[e.key] ?? e.value};
    void changed() => setState(() => _problem = null);
    return Body([
      if (titles) Choices(legend: 'What do you need?', value: _type, onChanged: (v) => setState(() { _type = v; _problem = null; }),
        options: const [('record', 'A record', 'Shows what you had and when, who worked on it, and what others may do with it.'),
          ('title', 'A title with shares', 'For something several people own together: shares everyone confirms, sources, '
            'terms that travel along, transfers.')]),
      PickTile(label: 'Kind', value: _isTitle ? _titleKind : _kind, options: {
          for (final k in _isTitle ? titleKinds : strList(widget.settings['kinds'])) k: itemLabels[k] ?? k},
        onChanged: (v) => setState(() { _isTitle ? _titleKind = v : _kind = v; })),
      padded(TextField(key: const Key('ip-name'), controller: _name, maxLength: 300, onChanged: (_) => changed(),
        decoration: const InputDecoration(labelText: 'Name'))),
      if (!_isTitle && _kind == 'idea' && _file == null) ...[
        padded(TextField(key: const Key('ip-idea'), controller: _idea, minLines: 3, maxLines: 8, onChanged: (_) => changed(),
          decoration: const InputDecoration(labelText: 'The idea', helperMaxLines: 4,
            helperText: 'Stays on this phone; only a fingerprint is sent. Keep the exact text: without it nobody can compare.'))),
        padded(Align(alignment: AlignmentDirectional.centerStart, child: TextButton(
          onPressed: _idea.text.trim().isEmpty ? null : () => act(context, () => ipFiles.share('idea.txt',
            utf8.encode(_idea.text), mimeType: 'text/plain')),
          child: const Text('Keep a copy of the text')))),
      ],
      FilePick(label: _asText ? 'a file that describes it' : 'the file', value: _file,
        onChanged: (f) => setState(() { _file = f; _problem = null; })),
      padded(TextField(controller: _about, minLines: 2, maxLines: 6, maxLength: _isTitle ? 2000 : 20000,
        decoration: InputDecoration(labelText: _isTitle ? 'Why these people own it (optional)' : 'Description (optional)',
          helperText: _seen.visibility == 'public' ? 'Everyone can read this.' : null))),
      if (_isTitle) ...[
        SharesField(value: _shares, groupId: _seen.visibility == 'group' ? _seen.groupId : null,
          onChanged: (v) => setState(() { _shares = v; _problem = null; })),
        const SectionTitle('Worked on it, without a share (optional)'),
        PeoplePicker(label: 'Add someone who helped', value: _helpers, exclude: {for (final r in _shares) if (r.id != null) r.id!},
          onChanged: (v) => setState(() => _helpers = v), hint: 'They confirm the page too.'),
      ] else ...[
        ContributorsField(value: _who, meId: widget.me.id, onChanged: (v) => setState(() => _who = v)),
        LicenceField(value: _licence, options: options, custom: _custom, onChanged: (v) => setState(() => _licence = v)),
      ],
      VisibilityField(value: _seen, warning: str(widget.settings['disclosure_warning']), onChanged: _seenChanged),
      SwitchListTile(title: const Text('Patent-safe mode'), value: _safe,
        subtitle: const Text('For something you may want to patent. Agora asks again every time before anything here becomes public.'),
        onChanged: (v) => setState(() => _safe = v)),
      if (_seen.visibility == 'group' && _work.isNotEmpty) PickTile(label: 'Link logged work (optional)', value: _workId,
        options: {'': 'None', ..._work}, onChanged: (v) => setState(() => _workId = v)),
      if (_problem != null) padded(ProblemText(_problem!)),
      padded(FilledButton(key: const Key('ip-register'), onPressed: _busy ? null : _submit,
        child: Text(_busy ? 'Registering…' : 'Register'))),
      padded(small(context, str(widget.settings['statement']))),
    ]);
  }
}
