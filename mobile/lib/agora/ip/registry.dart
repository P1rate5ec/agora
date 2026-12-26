import 'package:material_ui/material_ui.dart';

import '../widgets/empty_note.dart';
import '../api/json_http.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'api.dart';
import 'models.dart';
import 'record.dart';
import 'registry_new.dart';
import 'title_page.dart';
import 'widgets.dart';

/// IP registry: what I registered, what lists me, and what others made public. It records claims; it does not decide
/// who owns what.
class RegistryScreen extends StatefulWidget {
  const RegistryScreen({super.key});

  @override
  State<RegistryScreen> createState() => _RegistryScreenState();
}

class _RegistryScreenState extends State<RegistryScreen> {
  int _version = 0;

  void _reload() {
    if (mounted) setState(() => _version++);
  }

  @override
  Widget build(BuildContext context) => IpGate(module: 'ipregistry', title: 'IP registry', builder: (context) {
    final api = ipApi(context);
    return DefaultTabController(length: 2, child: Scaffold(
      appBar: AppBar(title: const Text('IP registry'),
        bottom: const TabBar(tabs: [Tab(text: 'Mine'), Tab(text: 'Browse')])),
      floatingActionButton: FloatingActionButton.extended(key: const Key('register'), icon: const Icon(Icons.add_rounded),
        label: const Text('Register'), onPressed: () async {
          await push<void>(context, const NewItemScreen());
          _reload();
        }),
      body: AgoraLoader<Json>(key: ValueKey(_version), load: api.ipSettings, builder: (context, settings, _) {
        final titles = boolean(settings['titles_enabled']);
        return TabBarView(children: [
          _Mine(titlesOn: titles, onChanged: _reload),
          _Browse(titlesOn: titles),
        ]);
      })));
  });
}

Widget titleState(Json t) => boolean(t['my_answer_needed'])
  ? const StateLine('Needs your answer', tone: Tone.warn, glyph: 'consent')
  : t['status'] == 'disputed' ? const StateLine('Disputed', tone: Tone.bad, glyph: 'dispute')
  : t['status'] == 'confirmed' ? const StateLine('Confirmed by everyone listed with an account', tone: Tone.ok, glyph: 'done')
  : const StateLine('Claimed, not confirmed by everyone', tone: Tone.quiet, glyph: 'wait');

Widget _row(BuildContext context, {required String glyph, required String title, required List<Widget> lines,
    required VoidCallback onTap}) => Card(margin: const EdgeInsets.symmetric(horizontal: 12, vertical: 6), child: ListTile(
  leading: AgoraGlyph(glyph), title: Text(title), onTap: onTap,
  subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: lines)));

Widget recordRow(BuildContext context, Json r, VoidCallback onTap) {
  final waiting = integer(r['waiting_contributors']);
  return _row(context, glyph: r['kind'] == 'idea' ? 'know' : 'resources', title: str(r['title']), onTap: onTap, lines: [
    Text('Record · ${itemLabels[r['kind']] ?? r['kind']} · ${boolean(r['is_owner']) ? 'yours' : str(r['owner_name'])} · ${day(r['created_at'])}'),
    if (boolean(r['my_answer_needed'])) StateLine('${str(r['owner_name'])} says you worked on it. Is that right?',
      tone: Tone.warn, glyph: 'consent')
    else if (boolean(r['is_owner']) && waiting > 0) StateLine(
      '$waiting ${waiting == 1 ? 'person has' : 'people have'} not answered yet', tone: Tone.quiet, glyph: 'wait'),
  ]);
}

Widget titleRow(BuildContext context, Json t, VoidCallback onTap) => _row(context, glyph: 'right', title: str(t['title']),
  onTap: onTap, lines: [
    Text('Title · ${itemLabels[t['item_kind']] ?? t['item_kind']} · ${boolean(t['is_creator']) ? 'made by you' : str(t['created_by_name'])} · ${day(t['created_at'])}'),
    titleState(t),
  ]);

/// A change that needs several people's yes. Agreeing to make something public shows the patent warning first.
class ChangeCard extends StatelessWidget {
  const ChangeCard({super.key, required this.change, required this.warning, required this.meId, required this.onDone});

  final Json change;
  final String warning, meId;
  final VoidCallback onDone;

  static const _done = {'done': 'Done', 'declined': 'Someone said no', 'withdrawn': 'Taken back',
    'outdated': 'The page changed in the meantime, so this no longer applies'};

  @override
  Widget build(BuildContext context) {
    final api = ipApi(context);
    final c = change;
    final id = str(c['id']);
    final open = c['status'] == 'open';
    final waiting = [for (final u in strList(c['needed'])) if (!strList(c['agreed']).contains(u))
      u == meId ? 'you' : who(c['people'], u)];
    final item = c['item'] == null ? null : obj(c['item']);
    Future<void> refuse(String done) async {
      if (await act(context, () => api.refuseChange(id), done: done)) onDone();
    }
    return Panel(title: item == null ? 'Proposed change' : str(item['title']), children: [
      Text(changeText(c)),
      if (!open) StateLine(_done['${c['status']}'] ?? str(c['status']), tone: Tone.quiet, glyph: 'stop')
      else small(context, 'Asked ${day(c['created_at'])}. Waiting for ${waiting.join(', ')}.'),
      if (open) ButtonRow([
        if (boolean(c['my_answer_needed'])) ...[
          FilledButton(key: Key('agree-$id'), child: const Text('Agree'), onPressed: () async {
            final agreed = c['kind'] == 'public'
              ? await confirmPublish(context, warning, () => api.agreeChange(id, acknowledgeDisclosure: true))
              : await confirmAndRun(context, title: 'Agree?', action: 'Agree', run: () => api.agreeChange(id),
                  body: c['kind'] == 'transfer' ? 'The share moves as soon as everyone asked has agreed.'
                    : 'It applies as soon as everyone asked has agreed.');
            if (agreed) onDone();
          }),
          OutlinedButton(key: Key('refuse-$id'), onPressed: () => refuse('Declined'), child: const Text('Say no')),
        ] else if (c['proposed_by'] == meId)
          OutlinedButton(onPressed: () => refuse('Taken back'), child: const Text('Take it back')),
      ]),
      ReportContent('ipregistry:change', id, 'this proposal', mine: c['proposed_by'] == meId),
    ]);
  }
}

/// The patent warning with its box, then [run]. For anything that would make something public.
Future<bool> confirmPublish(BuildContext context, String warning, Future<Object?> Function() run) async =>
  await showDialog<bool>(context: context, builder: (_) => _Publish(warning, run)) ?? false;

class _Publish extends StatefulWidget {
  const _Publish(this.warning, this.run);
  final String warning;
  final Future<Object?> Function() run;

  @override
  State<_Publish> createState() => _PublishState();
}

class _PublishState extends State<_Publish> {
  bool _understood = false, _busy = false;
  String? _problem;

  @override
  Widget build(BuildContext context) => AlertDialog(scrollable: true, insetPadding: const EdgeInsets.all(12),
    title: const Text('Agree to publish?'), contentPadding: const EdgeInsets.all(8),
    content: Column(mainAxisSize: MainAxisSize.min, children: [
      PublishWarning(warning: widget.warning, understood: _understood, onChanged: (v) => setState(() => _understood = v)),
      if (_problem != null) ProblemText(_problem!),
    ]),
    actions: [
      TextButton(onPressed: _busy ? null : () => Navigator.pop(context, false), child: const Text('Cancel')),
      FilledButton(key: const Key('confirm-publish'), onPressed: !_understood || _busy ? null : () async {
        setState(() { _busy = true; _problem = null; });
        try {
          await widget.run();
          if (context.mounted) Navigator.pop(context, true);
        } catch (e) {
          if (mounted) setState(() { _busy = false; _problem = friendlyError(e); });
        }
      }, child: const Text('Agree and publish')),
    ]);
}

class _Mine extends StatelessWidget {
  const _Mine({required this.titlesOn, required this.onChanged});
  final bool titlesOn;
  final VoidCallback onChanged;

  @override
  Widget build(BuildContext context) {
    final api = ipApi(context);
    Future<void> open(Widget w) async {
      await push<void>(context, w);
      onChanged();
    }
    return AgoraLoader<(List<Json>, List<Json>, List<Json>, List<Json>, String, String)>(
      load: () async {
        final mine = await api.records();
        final listed = await api.sharedRecords();
        final titles = titlesOn ? await api.myTitles() : <Json>[];
        final changes = titlesOn ? await api.myChanges() : <Json>[];
        final me = changes.isEmpty ? '' : (await api.me()).id;
        final warning = changes.isEmpty ? '' : str((await api.ipSettings())['disclosure_warning']);
        return (mine, listed, titles, changes, me, warning);
      },
      builder: (context, data, reload) {
        final (mine, listed, titles, changes, me, warning) = data;
        Widget record(Json r) => recordRow(context, r, () => open(RecordScreen(recordId: str(r['id']))));
        Widget title(Json t) => titleRow(context, t, () => open(TitleScreen(titleId: str(t['id']))));
        final open_ = changes.where((c) => boolean(c['my_answer_needed'])).toList();
        final waiting = [
          for (final r in listed) if (boolean(r['my_answer_needed'])) record(r),
          for (final t in titles) if (boolean(t['my_answer_needed'])) title(t)];
        final yours = [for (final t in titles) if (!boolean(t['my_answer_needed'])) title(t), for (final r in mine) record(r)];
        final others = [for (final r in listed) if (!boolean(r['my_answer_needed'])) record(r)];
        if (mine.isEmpty && listed.isEmpty && titles.isEmpty && open_.isEmpty) {
          return emptyPage(glyph: 'right', title: 'Nothing registered yet',
            text: 'Register a dataset, some code, a result or an idea: you get a page that shows what you had and when.');
        }
        return Body([
          if (open_.isNotEmpty || waiting.isNotEmpty) const SectionTitle('Waiting for you'),
          for (final c in open_) ChangeCard(change: c, warning: warning, meId: me, onDone: reload),
          ...waiting,
          if (yours.isNotEmpty) const SectionTitle('Yours'),
          ...yours,
          if (others.isNotEmpty) const SectionTitle('Others that list you'),
          ...others,
        ]);
      });
  }
}

class _Browse extends StatefulWidget {
  const _Browse({required this.titlesOn});
  final bool titlesOn;

  @override
  State<_Browse> createState() => _BrowseState();
}

class _BrowseState extends State<_Browse> {
  static const _page = 20;
  final _q = TextEditingController();
  String _what = 'records', _kind = '';
  List<Json> _rows = [];
  Object? _error;
  bool _loading = true, _end = false;
  int _run = 0;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_run == 0) _load();
  }

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  Future<void> _load({bool more = false}) async {
    final run = ++_run;
    final api = ipApi(context);
    setState(() { _loading = true; _error = null; if (!more) _rows = []; });
    try {
      final load = _what == 'titles' ? api.publicTitles : api.publicRecords;
      final next = await load(q: _q.text.trim(), kind: _kind.isEmpty ? null : _kind, offset: more ? _rows.length : 0,
        limit: _page);
      if (mounted && run == _run) setState(() { _rows = [..._rows, ...next]; _end = next.length < _page; _loading = false; });
    } catch (e) {
      if (mounted && run == _run) setState(() { _error = e; _loading = false; });
    }
  }

  @override
  Widget build(BuildContext context) {
    final titles = _what == 'titles';
    final kinds = titles ? titleKinds : const ['idea', 'dataset', 'code', 'result'];
    return Body([
      padded(TextField(key: const Key('ip-search'), controller: _q, maxLength: 200, textInputAction: TextInputAction.search,
        onSubmitted: (_) => _load(), decoration: InputDecoration(labelText: 'Search', counterText: '',
          suffixIcon: IconButton(tooltip: 'Search', icon: const Icon(Icons.search_rounded), onPressed: _load)))),
      if (widget.titlesOn) PickTile(label: 'Show', value: _what,
        options: const {'records': 'Records', 'titles': 'Titles with shares'},
        onChanged: (v) { _what = v; _kind = ''; _load(); }),
      PickTile(label: 'Kind', value: _kind, options: {'': 'Every kind', for (final k in kinds) k: itemLabels[k]!},
        onChanged: (v) { _kind = v; _load(); }),
      for (final x in _rows) titles
        ? titleRow(context, x, () => push<void>(context, TitleScreen(titleId: str(x['id']))))
        : recordRow(context, x, () => push<void>(context, RecordScreen(recordId: str(x['id'])))),
      if (_error != null) AgoraErrorState(error: _error!, onRetry: () => _load(more: _rows.isNotEmpty))
      else if (_loading) const Center(child: CircularProgressIndicator(semanticsLabel: 'Loading'))
      else if (_rows.isEmpty) padded(Text(_q.text.isNotEmpty || _kind.isNotEmpty
        ? 'Nothing found. Try fewer words or another kind.' : 'No member has made anything public yet.'))
      else if (!_end) padded(OutlinedButton(onPressed: () => _load(more: true), child: const Text('Show more'))),
    ]);
  }
}
