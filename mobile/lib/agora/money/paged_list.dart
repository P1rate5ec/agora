import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart' show AgoraApiException;
import '../widgets/errors.dart';
import '../widgets/parts.dart';

/// Not theirs to see any more: what was on the screen must not stay there.
bool _gone(Object e) => e is AgoraApiException && const [401, 403, 404].contains(e.statusCode);

/// A list page by page: loading, error with retry, empty, "Show more", and pull to refresh. [header] stays while the list
/// loads or fails. A new [query] starts again.
class PagedList<T> extends StatefulWidget {
  const PagedList({super.key, required this.load, required this.row, required this.empty, this.header = const [],
    this.footer = const [], this.query, this.order});

  final Future<(List<T> items, String? next)> Function(String? cursor) load;

  /// [reload]: after something changed on the row's own screen.
  final Widget Function(BuildContext context, T item, Future<void> Function() reload) row;
  final Widget empty;
  final List<Widget> header;
  final List<Widget> footer;
  final Object? query;

  /// Sorts what is loaded (for example: what waits for the member first).
  final List<T> Function(List<T> items)? order;

  @override
  State<PagedList<T>> createState() => _PagedListState<T>();
}

class _PagedListState<T> extends State<PagedList<T>> {
  List<T>? _items;
  String? _next;
  Object? _error, _moreError;
  bool _more = false;
  int _seq = 0;

  @override
  void initState() {
    super.initState();
    _reload();
  }

  @override
  void didUpdateWidget(PagedList<T> old) {
    super.didUpdateWidget(old);
    if (old.query == widget.query) return;
    _items = null;
    _reload();
  }

  Future<void> _reload() async {
    final seq = ++_seq;
    _error = _moreError = null;
    _more = false;
    try {
      final (items, next) = await widget.load(null);
      if (mounted && seq == _seq) setState(() { _items = items; _next = next; });
    } catch (e) {
      if (!mounted || seq != _seq) return;
      // What is on the screen stays when only the refresh failed.
      if (_items == null || _gone(e)) {
        setState(() { _items = null; _error = e; });
      } else {
        showAgoraError(context, e, doing: 'refresh');
      }
    }
  }

  Future<void> _showMore() async {
    final seq = _seq;
    setState(() { _more = true; _moreError = null; });
    try {
      final (items, next) = await widget.load(_next);
      if (mounted && seq == _seq) setState(() { _items = [..._items!, ...items]; _next = next; });
    } catch (e) {
      if (mounted && seq == _seq) setState(() => _moreError = e);
    } finally {
      if (mounted && seq == _seq) setState(() => _more = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final items = _items;
    final rows = items == null ? const <Never>[] : widget.order?.call(items) ?? items;
    final below = <Widget>[
      if (items == null) Padding(padding: const EdgeInsets.all(32), child: _error == null
        ? const Center(child: CircularProgressIndicator(semanticsLabel: 'Loading'))
        : AgoraErrorState(error: _error!, onRetry: () {
            setState(() => _error = null);
            _reload();
          }))
      else if (items.isEmpty) widget.empty,
      if (_moreError != null) Padding(padding: const EdgeInsets.symmetric(horizontal: 16),
        child: ProblemText(friendlyError(_moreError!))),
      if (items != null && _next != null) Center(child: Padding(padding: const EdgeInsets.all(12), child: OutlinedButton(
        onPressed: _more ? null : _showMore, child: Text(_more ? 'Loading…' : 'Show more')))),
      ...widget.footer,
      const SizedBox(height: 24),
    ];
    return RefreshIndicator(onRefresh: _reload, child: ListView.builder(
      physics: const AlwaysScrollableScrollPhysics(),
      itemCount: widget.header.length + rows.length + below.length,
      itemBuilder: (context, i) {
        if (i < widget.header.length) return widget.header[i];
        final at = i - widget.header.length;
        return at < rows.length ? widget.row(context, rows[at], _reload) : below[at - rows.length];
      }));
  }
}


/// A plain list with everything on it, refreshed by pulling. For screens that are one thing, not a list.
class PageBody extends StatelessWidget {
  const PageBody({super.key, required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => ListView(physics: const AlwaysScrollableScrollPhysics(),
    padding: const EdgeInsets.only(top: 6, bottom: 32), children: children);
}

/// Loads once, shows [builder], and keeps the page on the screen when only a later refresh fails.
class PageLoader<T> extends StatefulWidget {
  const PageLoader({super.key, required this.load, required this.builder});

  final Future<T> Function() load;
  final List<Widget> Function(BuildContext context, T data, Future<void> Function() reload) builder;

  @override
  State<PageLoader<T>> createState() => PageLoaderState<T>();
}

class PageLoaderState<T> extends State<PageLoader<T>> {
  T? _data;
  Object? _error;
  int _seq = 0;

  @override
  void initState() {
    super.initState();
    reload();
  }

  Future<void> reload() async {
    final seq = ++_seq;
    try {
      final d = await widget.load();
      if (mounted && seq == _seq) setState(() { _data = d; _error = null; });
    } catch (e) {
      if (!mounted || seq != _seq) return;
      if (_data == null || _gone(e)) {
        setState(() { _data = null; _error = e; });
      } else {
        showAgoraError(context, e, doing: 'refresh');
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_data case final T d?) return RefreshIndicator(onRefresh: reload, child: PageBody(children: widget.builder(context, d, reload)));
    if (_error case final Object e) {
      return AgoraErrorState(error: e, onRetry: () {
        setState(() => _error = null);
        reload();
      });
    }
    return const Center(child: CircularProgressIndicator(semanticsLabel: 'Loading'));
  }
}
