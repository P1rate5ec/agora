import 'package:material_ui/material_ui.dart';

import '../widgets/empty_note.dart';
import '../api/json_http.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'api.dart';
import 'files.dart';
import 'models.dart';
import 'proof.dart' show fileName;
import 'registry.dart';
import 'title_page.dart';
import 'widgets.dart';

/// Clean Title: what an item was declared to be built from, checked against a planned use. My checks, newest first.
class CleanTitleScreen extends StatefulWidget {
  const CleanTitleScreen({super.key});

  @override
  State<CleanTitleScreen> createState() => _CleanTitleScreenState();
}

class _CleanTitleScreenState extends State<CleanTitleScreen> {
  int _version = 0;

  @override
  Widget build(BuildContext context) => IpGate(module: 'cleantitle', title: 'Clean Title', builder: (context) {
    final api = ipApi(context);
    Future<void> open(Widget w) async {
      await push<void>(context, w);
      if (mounted) setState(() => _version++);
    }
    return Scaffold(appBar: AppBar(title: const Text('Clean Title')),
      floatingActionButton: FloatingActionButton.extended(key: const Key('new-check'), icon: const Icon(Icons.add_rounded),
        label: const Text('New check'), onPressed: () => open(const NewCheckScreen())),
      body: AgoraLoader<List<Json>>(key: ValueKey(_version), load: api.reports, builder: (context, reports, _) => reports.isEmpty
        ? emptyPage(glyph: 'clean', title: 'No checks yet',
          text: 'Check an item before you build on it, buy it or sell it.')
        : Body([for (final r in reports) Card(margin: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
            child: ListTile(leading: const AgoraGlyph('clean'), title: Text(str(r['item_title'])),
              subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text('For ${planLine(r)} · checked ${day(r['checked_at'])}'), reportState(r)]),
              onTap: () => open(ReportScreen(reportId: str(r['report_id'])))))])));
  });
}

Widget reportState(Json r) {
  if (boolean(r['out_of_date'])) return const StateLine('Out of date', tone: Tone.quiet, glyph: 'forget');
  final found = objList(r['upstream']).isNotEmpty;
  return switch (r['status']) {
    'conflicts' => StateLine(str(r['summary']), tone: Tone.bad, glyph: 'dispute'),
    'warnings' => StateLine(str(r['summary']), tone: Tone.warn, glyph: 'caution'),
    _ => StateLine(str(r['summary']), tone: found ? Tone.ok : Tone.quiet, glyph: found ? 'done' : 'question'),
  };
}

/// Pick an item (by name) and what you plan to do with it, then run the check.
class NewCheckScreen extends StatelessWidget {
  const NewCheckScreen({super.key, this.itemId, this.again});

  /// The item opened from its own page (it may not be in either list).
  final String? itemId;
  /// An earlier report to run again with the same plan.
  final Json? again;

  @override
  Widget build(BuildContext context) => IpGate(module: 'cleantitle', title: 'New check', builder: (context) {
    final api = ipApi(context);
    final wanted = strOrNull(again?['item_id']) ?? itemId;
    return Scaffold(appBar: AppBar(title: const Text('New check')), body: AgoraLoader<Map<String, String>>(
      load: () async {
        final rows = [...await api.myTitles(), ...await api.publicTitles(limit: 100)];
        if (wanted != null && !rows.any((t) => t['id'] == wanted)) {
          try {
            rows.insert(0, await api.title(wanted));
          } catch (_) {
            // Not visible: it is not offered.
          }
        }
        return {for (final t in rows) str(t['id']): '${t['title']} (${boolean(t['is_creator']) ? 'yours' : t['created_by_name']})'};
      },
      builder: (context, items, _) => items.isEmpty
        ? Body([const EmptyNote(glyph: 'clean', title: 'No title to check yet',
              text: 'Clean Title reads what a title in the IP registry says it was built from. Register one first, or '
                'ask the owner to let you see theirs.'),
            if (ipFeatureOn(context, 'ipregistry')) padded(OutlinedButton(
              onPressed: () => push<void>(context, const RegistryScreen()), child: const Text('Open the IP registry')))])
        : _CheckForm(api: api, items: items, wanted: wanted, again: again)));
  });
}

class _CheckForm extends StatefulWidget {
  const _CheckForm({required this.api, required this.items, this.wanted, this.again});
  final IpApi api;
  final Map<String, String> items;
  final String? wanted;
  final Json? again;

  @override
  State<_CheckForm> createState() => _CheckFormState();
}

class _CheckFormState extends State<_CheckForm> {
  late final _use = obj(widget.again?['intended_use']);
  late String _id = widget.items.containsKey(widget.wanted) ? widget.wanted! : '';
  late String _purpose = str(_use['purpose'], 'commercial');
  late final _field = TextEditingController(text: str(_use['field']));
  late bool _changes = _use['derivative'] != false;
  DateTime? _on;
  bool _busy = false;
  String? _problem;

  @override
  void dispose() {
    _field.dispose();
    super.dispose();
  }

  Future<void> _check() async {
    if (_id.isEmpty) return setState(() => _problem = 'Choose the item.');
    setState(() { _busy = true; _problem = null; });
    Json? report;
    final field = _field.text.trim();
    final ok = await act(context, () async => report = await widget.api.check({'item_id': _id, 'purpose': _purpose,
      if (field.isNotEmpty) 'field': field, if (_on != null) 'on': dayText(_on), 'derivative': _changes}));
    if (!mounted) return;
    setState(() => _busy = false);
    if (ok) {
      await Navigator.of(context).pushReplacement(
        MaterialPageRoute<void>(builder: (_) => ReportScreen(reportId: str(report!['report_id']))));
    }
  }

  @override
  Widget build(BuildContext context) => Body([
    PickTile(key: const Key('ct-item'), label: 'What do you want to check?', value: _id, options: widget.items,
      onChanged: (v) => setState(() { _id = v; _problem = null; })),
    Choices(legend: 'What do you want to do with it?', value: _purpose, onChanged: (v) => setState(() => _purpose = v),
      options: const [('commercial', 'Use it commercially', 'Sell it, license it, or use it inside a product.'),
        ('research', 'Use it for research', 'Without selling anything.'),
        ('redistribution', 'Pass it on', 'Publish it or give copies to others.')]),
    padded(TextField(controller: _field, maxLength: 300, decoration: const InputDecoration(
      labelText: 'In which field? (optional)', helperText: 'Some terms allow only one field.', helperMaxLines: 3))),
    ListTile(leading: const Icon(Icons.event_rounded), title: const Text('From when? (optional)'),
      subtitle: Text(_on == null ? 'Today' : dayText(_on)), onTap: () async {
        final today = DateUtils.dateOnly(DateTime.now());
        final d = await showDatePicker(context: context, initialDate: _on ?? today, firstDate: today,
          lastDate: DateTime(today.year + 100));
        if (d != null && mounted) setState(() => _on = d);
      }),
    SwitchListTile(title: const Text('I will change it or build on it'), value: _changes,
      onChanged: (v) => setState(() => _changes = v)),
    if (_problem != null) padded(ProblemText(_problem!)),
    padded(FilledButton(key: const Key('ct-run'), onPressed: _busy ? null : _check, child: Text(_busy ? 'Checking…' : 'Check'))),
    padded(small(context, 'Agora reads what was declared. It cannot find sources nobody declared, or tell whether a '
      'declaration is true.')),
  ]);
}

/// One report: findings in plain words, the declared sources, share as text, delete. Attaching it to a deal is done on
/// the web (deals are not made on the phone).
class ReportScreen extends StatelessWidget {
  const ReportScreen({super.key, required this.reportId});
  final String reportId;

  @override
  Widget build(BuildContext context) => IpGate(module: 'cleantitle', title: 'Report', builder: (context) {
    final api = ipApi(context);
    return Scaffold(appBar: AppBar(title: const Text('Report')), body: AgoraLoader<Json>(
      load: () => api.report(reportId), builder: (context, r, _) => Body(_content(context, api, r))));
  });

  List<Widget> _content(BuildContext context, IpApi api, Json r) {
    const order = {'conflict': 0, 'warning': 1, 'info': 2};
    final findings = [...objList(r['findings'])]..sort((a, b) => (order[a['severity']] ?? 3) - (order[b['severity']] ?? 3));
    final upstream = objList(r['upstream']);
    final canOpen = boolean(r['can_open_item']) && ipFeatureOn(context, 'ipregistry');
    final title = str(r['item_title']);
    return [
      Panel(title: title, children: [
        reportState(r),
        if (boolean(r['out_of_date'])) NextLine('${strList(r['out_of_date_reasons']).join(' ')} The findings below are what '
          'was true on ${day(r['checked_at'])}.'),
        Fact('Item', '$title · ${itemLabels[r['item_kind']] ?? r['item_kind']}'),
        Fact('Planned use', planLine(r)),
        Fact('Checked', day(r['checked_at'])),
        ButtonRow([
          if (boolean(r['mine']) && boolean(r['can_open_item'])) FilledButton(key: const Key('ct-again'),
            onPressed: () => push<void>(context, NewCheckScreen(again: r)), child: const Text('Check again')),
          if (canOpen) OutlinedButton(onPressed: () => push<void>(context, TitleScreen(titleId: str(r['item_id']))),
            child: const Text('Open the item')),
          OutlinedButton(key: const Key('ct-share'), child: const Text('Share as text'), onPressed: () => act(context,
            () => ipFiles.shareText(fileName(title, '-clean-title.txt'), reportAsText(r)))),
        ]),
      ]),
      if (findings.isNotEmpty) const SectionTitle('What we found'),
      for (final f in findings) Panel(children: [
        StateLine(levelWords[f['severity']] ?? str(f['severity']),
          tone: f['severity'] == 'conflict' ? Tone.bad : f['severity'] == 'warning' ? Tone.warn : Tone.quiet,
          glyph: f['severity'] == 'conflict' ? 'dispute' : f['severity'] == 'warning' ? 'caution' : 'read'),
        if (obj(f['upstream'])['title'] != null) Text('${obj(f['upstream'])['title']}'
          '${obj(f['upstream'])['licence'] == null ? '' : ' · ${licenceName(obj(f['upstream'])['licence'])}'}',
          style: const TextStyle(fontWeight: FontWeight.w600)),
        Text(str(f['message'])),
        NextLine(str(f['next_step'])),
        ButtonRow([for (final l in objList(f['links'])) if (l['title_id'] != null && ipFeatureOn(context, 'ipregistry'))
          TextButton(onPressed: () => push<void>(context, TitleScreen(titleId: str(l['title_id']))),
            child: Text(str(l['label'])))
          else if (str(l['url']).startsWith('http')) SelectableText('${l['label']}: ${l['url']}', minLines: 1)]),
      ]),
      if (upstream.isNotEmpty) Panel(title: 'What it was declared to be built from', children: [
        for (final u in upstream) Padding(padding: EdgeInsets.only(left: (integer(u['depth']) - 1).clamp(0, 4) * 12, bottom: 4),
          child: Text('${u['title']} · ${licenceName(u['licence'])}')),
      ]),
      if (r['deal_id'] != null) padded(const NextLine('This report is attached to a deal. Both sides can read it, and it '
        'stays there.'))
      else if (boolean(r['mine'])) ...[
        padded(small(context, 'To use this report in a deal, attach it on the web.')),
        padded(Align(alignment: AlignmentDirectional.centerStart, child: OutlinedButton(key: const Key('ct-delete'),
          child: const Text('Delete this report'), onPressed: () async {
            if (await confirmAndRun(context, title: 'Delete it for good?', action: 'Delete', danger: true,
                run: () => api.deleteReport(reportId)) && context.mounted) {
              Navigator.pop(context);
            }
          }))),
      ],
      padded(small(context, str(r['statement']))),
    ];
  }
}
