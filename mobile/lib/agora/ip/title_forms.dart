/// Changing a title: terms, shares, a transfer and a source. Request bodies are the web's.
library;

import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'api.dart';
import 'models.dart';
import 'registry_forms.dart';
import 'widgets.dart';

class TermsScreen extends StatefulWidget {
  const TermsScreen({super.key, required this.api, required this.title, required this.warning});
  final IpApi api;
  final Json title;
  final String warning;

  @override
  State<TermsScreen> createState() => _TermsScreenState();
}

class _TermsScreenState extends State<TermsScreen> {
  late final _terms = obj(widget.title['terms']);
  late String _key = str(_terms['licence_key'], 'CC-BY-4.0');
  late final _own = TextEditingController(text: str(_terms['custom_text']));
  late final _field = TextEditingController(text: str(obj(_terms['properties'])['field_of_use']));
  DateTime? _until;
  String _commercial = '', _derivatives = '';
  late final Future<Json> _licences = widget.api.licences();
  bool _understood = false;

  /// Own words on a public title are published with it.
  bool get _publishes => widget.title['visibility'] == 'public' && _key == 'custom' && _own.text.trim().isNotEmpty;

  @override
  void initState() {
    super.initState();
    _own.addListener(() => setState(() {}));
  }

  @override
  void dispose() {
    _own.dispose();
    _field.dispose();
    super.dispose();
  }

  Future<String?> _submit() async {
    if (_key == 'commercial-field' && _field.text.trim().isEmpty) return 'Name the field in which it may be used.';
    if (_key == 'custom' && _own.text.trim().isEmpty) return 'Write your terms.';
    final publishes = _publishes;
    if (publishes && !_understood) return 'Read the note about patents and tick the box first.';
    final said = {if (_commercial.isNotEmpty) 'commercial': _commercial == 'yes',
      if (_derivatives.isNotEmpty) 'derivatives': _derivatives == 'yes'};
    final u = _until;
    final out = await widget.api.setTerms(str(widget.title['id']), {'licence_key': _key,
      'field_of_use': _key == 'commercial-field' ? _field.text.trim() : null,
      'expires_on': u == null ? null : dayText(u),
      'custom_text': _key == 'custom' ? _own.text : null,
      'declared': _key == 'custom' && said.isNotEmpty ? said : null,
      if (publishes) 'acknowledge_disclosure': _understood});
    if (mounted) showAgoraSnack(context, out['change'] != null ? 'Sent to the other owners' : 'Terms attached');
    return null;
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<Json>(future: _licences, builder: (context, snap) {
    if (!snap.hasData) {
      return Scaffold(appBar: AppBar(title: const Text('Terms')), body: Center(child: snap.hasError
        ? const Text('The licences could not be loaded. Go back and try again.')
        : const CircularProgressIndicator(semanticsLabel: 'Loading')));
    }
    const yesNo = {'': 'Not said', 'yes': 'Yes', 'no': 'No'};
    return FormScreen(title: 'Terms', action: 'Attach these terms', submit: _submit, children: (context, changed) => [
      LicenceField(value: _key, options: snap.data!, custom: _own, onChanged: (v) { _key = v; changed(); }),
      if (_key == 'commercial-field') padded(TextField(controller: _field, maxLength: 300,
        decoration: const InputDecoration(labelText: 'Field of use', helperText: 'For example: plant breeding.'))),
      if (_key == 'custom') ...[
        PickTile(label: 'Commercial use allowed?', value: _commercial, options: yesNo,
          onChanged: (v) { _commercial = v; changed(); }),
        PickTile(label: 'Changes allowed?', value: _derivatives, options: yesNo,
          onChanged: (v) { _derivatives = v; changed(); }),
      ],
      ListTile(leading: const Icon(Icons.event_rounded), title: const Text('Ends on (optional)'),
        subtitle: Text(_until == null ? 'No end date' : dayText(_until)), onTap: () async {
          final today = DateUtils.dateOnly(DateTime.now());
          final d = await showDatePicker(context: context, initialDate: _until ?? today, firstDate: today,
            lastDate: DateTime(today.year + 100));
          if (d != null) { _until = d; changed(); }
        }),
      if (widget.title['terms'] != null) padded(small(context,
        'New terms count from now on. What people already received under the old ones usually stays under those.')),
      if (_publishes) PublishWarning(warning: widget.warning, understood: _understood,
        onChanged: (v) { _understood = v; changed(); }),
    ]);
  });
}

class SharesScreen extends StatefulWidget {
  const SharesScreen({super.key, required this.api, required this.title});
  final IpApi api;
  final Json title;

  @override
  State<SharesScreen> createState() => _SharesScreenState();
}

class _SharesScreenState extends State<SharesScreen> {
  late List<ShareRow> _rows = [for (final o in objList(widget.title['owners'])) ShareRow(id: strOrNull(o['user_id']),
    name: str(o['display_name'], str(o['name'])), percent: percent(o['share_bps']), basis: str(o['basis']))];
  late List<Person> _helpers = [for (final u in strList(widget.title['contributor_ids']))
    (id: u, name: who(widget.title['people'], u))];

  @override
  Widget build(BuildContext context) => FormScreen(title: 'Change the shares', action: 'Propose these shares',
    submit: () async {
      final bad = shareProblem(_rows);
      if (bad != null) return bad;
      final c = await widget.api.proposeOwners(str(widget.title['id']), [for (final r in _rows) r.toJson()],
        [for (final p in _helpers) p.id]);
      if (context.mounted) showAgoraSnack(context, c['status'] == 'open' ? 'Sent to the other owners' : 'Shares changed');
      return null;
    },
    children: (context, changed) => [
      SharesField(value: _rows, groupId: strOrNull(widget.title['group_id']), onChanged: (v) { _rows = v; changed(); }),
      const SectionTitle('Worked on it, without a share'),
      PeoplePicker(label: 'Add someone who helped', value: _helpers, exclude: {for (final r in _rows) if (r.id != null) r.id!},
        onChanged: (v) { _helpers = v; changed(); }, hint: 'They confirm the page too.'),
      padded(small(context, 'Owners who already confirmed have to agree before this changes.')),
    ]);
}

class TransferScreen extends StatefulWidget {
  const TransferScreen({super.key, required this.api, required this.titleId, required this.meId, required this.mine});
  final IpApi api;
  final String titleId, meId;
  final int mine;

  @override
  State<TransferScreen> createState() => _TransferScreenState();
}

class _TransferScreenState extends State<TransferScreen> {
  List<Person> _to = [];
  late final _share = TextEditingController(text: percent(widget.mine));
  final _note = TextEditingController();

  @override
  void dispose() {
    _share.dispose();
    _note.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormScreen(title: 'Give my share to someone', action: 'Offer this share',
    submit: () async {
      final n = bps(_share.text) ?? 0;
      if (_to.isEmpty) return 'Choose who gets it.';
      if (n <= 0 || n > widget.mine) return 'Choose more than 0 and at most ${percent(widget.mine)}%.';
      await widget.api.transfer(widget.titleId, _to.first.id, n, _note.text.trim());
      if (context.mounted) showAgoraSnack(context, 'Offered. Nothing moves until they agree');
      return null;
    },
    children: (context, changed) => [
      PeoplePicker(label: 'To whom', value: _to, max: 1, exclude: {widget.meId}, onChanged: (v) { _to = v; changed(); }),
      padded(TextField(key: const Key('transfer-share'), controller: _share,
        keyboardType: const TextInputType.numberWithOptions(decimal: true),
        decoration: InputDecoration(labelText: 'How much, in percent', helperText: 'You have ${percent(widget.mine)}%.'))),
      padded(TextField(controller: _note, maxLength: 1000, decoration: const InputDecoration(labelText: 'Message (optional)'))),
      padded(small(context, 'This changes what the page says. If money is involved, use a deal. A page on Agora alone may '
        'not be enough to transfer legal rights.')),
    ]);
}

/// Another item on Agora, picked by name, or something from outside.
class SourceScreen extends StatefulWidget {
  const SourceScreen({super.key, required this.api, required this.title});
  final IpApi api;
  final Json title;

  @override
  State<SourceScreen> createState() => _SourceScreenState();
}

class _SourceScreenState extends State<SourceScreen> {
  String _where = 'outside', _kind = 'dataset', _licence = '', _parent = '';
  final _name = TextEditingController(), _url = TextEditingController(), _consent = TextEditingController(),
    _proof = TextEditingController();
  Map<String, String> _choices = const {};
  Json _licences = const {};

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final used = {for (final e in objList(widget.title['derived_from'])) str(e['parent_title_id']), str(widget.title['id'])};
    try {
      final mine = await widget.api.myTitles();
      final public = await widget.api.publicTitles(limit: 100);
      final licences = await widget.api.licences();
      if (!mounted) return;
      setState(() {
        _licences = licences;
        _choices = {for (final x in [...mine, ...public]) if (!used.contains(str(x['id'])))
          str(x['id']): '${x['title']} (${boolean(x['is_creator']) ? 'yours' : x['created_by_name']})'};
      });
    } catch (_) {
      // A source from outside can still be added.
    }
  }

  @override
  void dispose() {
    for (final c in [_name, _url, _consent, _proof]) {
      c.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormScreen(title: 'Add a source', action: 'Add source',
    submit: () async {
      final outside = _where == 'outside';
      if (outside ? _name.text.trim().isEmpty : _parent.isEmpty) return outside ? 'Name the source.' : 'Choose the item.';
      final consent = _consent.text.trim();
      final more = <String, Object?>{'consent_ref': consent.isEmpty ? null : consent,
        'evidence': _proof.text.split(RegExp(r'\s+')).where((x) => x.isNotEmpty).toList()};
      await widget.api.addSource(str(widget.title['id']), outside
        ? {'external': {'name': _name.text.trim(), 'url': _url.text.trim(), 'kind': _kind},
            'licence': _licence.isEmpty ? null : _licence, ...more}
        : {'parent_title_id': _parent, ...more});
      return null;
    },
    children: (context, changed) => [
      Choices(legend: 'Where is it?', value: _where, onChanged: (v) { _where = v; changed(); }, options: const [
        ('outside', 'Somewhere else', 'A dataset, package or model from the web, for example.'),
        ('agora', 'Registered on Agora', 'Its terms are read from its own page.')]),
      if (_where == 'agora') PickTile(label: 'Item', value: _parent, options: _choices,
        empty: _choices.isEmpty ? 'No other title you can see' : 'Choose…', onChanged: (v) { _parent = v; changed(); })
      else ...[
        padded(TextField(key: const Key('source-name'), controller: _name, maxLength: 300,
          decoration: const InputDecoration(labelText: 'Name'))),
        padded(TextField(controller: _url, maxLength: 2000, keyboardType: TextInputType.url, autocorrect: false,
          decoration: const InputDecoration(labelText: 'Web address (optional)', counterText: ''))),
        PickTile(label: 'Kind', value: _kind, options: {for (final k in titleKinds) k: itemLabels[k]!},
          onChanged: (v) { _kind = v; changed(); }),
        PickTile(label: 'Its licence', value: _licence, options: {'': 'I do not know', for (final k in _licences.keys) k: licenceName(k)},
          onChanged: (v) { _licence = v; changed(); }),
      ],
      padded(TextField(controller: _consent, maxLength: 300, decoration: const InputDecoration(
        labelText: 'Consent or ethics record (optional)', helperMaxLines: 6,
        helperText: 'If the data is about people: where the consent is recorded, for example an approval number. Outsiders '
          'only see that one is linked.'))),
      padded(TextField(controller: _proof, maxLines: 4, minLines: 2, autocorrect: false, decoration: const InputDecoration(
        labelText: 'Links that show it (optional)', helperText: 'One per line.'))),
    ]);
}
