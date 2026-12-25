/// Startups & business: the directory, briefs, and the member's own side (intros, hands, contact settings).
library;

import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../services.dart';
import '../widgets/errors.dart';
import 'api/business_api.dart';
import 'business_me.dart';
import 'business_org.dart';
import 'widgets.dart';

BusinessApi businessApi(BuildContext context) => BusinessApi(AgoraScope.of(context).agora.http);

const orgToolsOnTheWeb = 'Organisation pages, briefs, teams and business plans are arranged on the Agora website.';

class BusinessScreen extends StatelessWidget {
  const BusinessScreen({super.key, this.initialTab = 0});

  static const meTab = 2;
  final int initialTab;

  @override
  Widget build(BuildContext context) => ModuleGate(feature: Feature.business, title: 'Startups & business',
    child: DefaultTabController(length: 3, initialIndex: initialTab, child: Scaffold(
      appBar: AppBar(title: const Text('Startups & business'), bottom: const TabBar(isScrollable: true,
        tabAlignment: TabAlignment.start,
        tabs: [Tab(text: 'Directory'), Tab(text: 'Briefs'), Tab(text: 'Intros & settings')])),
      body: const TabBarView(children: [_Directory(), _Briefs(), MyBusinessTab()]))));
}

/// Pages of a list, a "Show more" button and the usual states.
class _Paged<T> extends StatefulWidget {
  const _Paged({super.key, required this.load, required this.row, required this.empty, required this.header});

  final Future<List<T>> Function(int offset) load;
  final Widget Function(T item, Future<void> Function() reload) row;
  final String empty;
  final List<Widget> header;

  @override
  State<_Paged<T>> createState() => _PagedState<T>();
}

class _PagedState<T> extends State<_Paged<T>> with Busy<_Paged<T>> {
  final List<T> _items = [];
  Object? _error;
  bool _loading = true, _more = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _reload());
  }

  Future<void> _reload() async {
    if (!mounted) return;
    setState(() { _loading = _items.isEmpty; _error = null; });
    try {
      final page = await widget.load(0);
      if (!mounted) return;
      setState(() {
        _items..clear()..addAll(page);
        _more = page.length >= BusinessApi.pageSize;
        _loading = false;
      });
    } catch (e) {
      if (mounted) setState(() { _error = e; _loading = false; });
    }
  }

  Future<void> _next() => act(() async {
    final page = await widget.load(_items.length);
    _items.addAll(page);
    _more = page.length >= BusinessApi.pageSize;
  }, doing: 'load more');

  @override
  Widget build(BuildContext context) => RefreshIndicator(onRefresh: _reload, child: Body([
    ...widget.header,
    if (_loading) const Padding(padding: EdgeInsets.all(32),
      child: Center(child: CircularProgressIndicator(semanticsLabel: 'Loading')))
    else if (_error != null) AgoraErrorState(error: _error!, onRetry: _reload)
    else ...[
      if (_items.isEmpty) Padding(padding: const EdgeInsets.all(24),
        child: Text(widget.empty, textAlign: TextAlign.center)),
      for (final item in _items) widget.row(item, _reload),
      if (_more) Buttons([TextButton(onPressed: busy ? null : _next, child: const Text('Show more'))]),
    ],
  ]));
}

class _Directory extends StatefulWidget {
  const _Directory();

  @override
  State<_Directory> createState() => _DirectoryState();
}

class _DirectoryState extends State<_Directory> {
  final _q = TextEditingController();
  String _asked = '';
  String _kind = '';

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  void _search() => setState(() => _asked = _q.text.trim());

  @override
  Widget build(BuildContext context) => _Paged<Org>(key: ValueKey('$_asked|$_kind'),
    load: (offset) => businessApi(context).directory(q: _asked, kind: _kind.isEmpty ? null : _kind, offset: offset),
    empty: 'No organisations match.',
    header: [
      TextField(controller: _q, maxLength: 100, textInputAction: TextInputAction.search,
        onSubmitted: (_) => _search(), decoration: InputDecoration(labelText: 'Search organisations', counterText: '',
          suffixIcon: IconButton(tooltip: 'Search', icon: const Icon(Icons.search), onPressed: _search))),
      Choice<String>(label: 'Kind', value: _kind,
        options: const {'': 'All', 'startup': 'Startups', 'business': 'Businesses'},
        onChanged: (v) => setState(() => _kind = v ?? '')),
    ],
    row: (o, reload) => OpenRow(title: o.name,
      lines: [if (o.tagline.isNotEmpty) o.tagline, [if (o.location.isNotEmpty) o.location, ...o.fields].join(' · ')],
      tags: [Tag(o.kind == 'business' ? 'Business' : 'Startup'), if (o.verified) const Tag('Verified', strong: true),
        if (o.openBriefs > 0) Tag('${o.openBriefs} open brief${o.openBriefs == 1 ? '' : 's'}')],
      onTap: () async {
        await push(context, OrgScreen(slug: o.slug));
        await reload();
      }));
}

class _Briefs extends StatelessWidget {
  const _Briefs();

  @override
  Widget build(BuildContext context) => _Paged<Brief>(
    load: (offset) => businessApi(context).briefs(offset: offset),
    empty: 'No open briefs right now.',
    header: const [Muted('What organisations are looking for. They never see who looked. They learn about you only '
      'if you say you are interested.')],
    row: (b, reload) => BriefBox(key: ValueKey('${b.id}:${b.raised}'), brief: b, reload: reload));
}
