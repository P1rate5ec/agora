import 'package:material_ui/material_ui.dart';

import '../api/feed_models.dart';
import '../api/json_http.dart';
import '../services.dart';
import 'errors.dart';
import 'parts.dart';
import 'post_tile.dart';

/// Asks for one page; [cursor] is the previous page's `nextMaxId`.
typedef PostPage = Future<FeedTimeline> Function(String? cursor);

/// Posts page by page: loading, error with retry, empty, and more as the reader nears the end.
class PostList extends StatefulWidget {
  const PostList({super.key, required this.load, required this.empty, this.header = const [], this.notLinked,
    this.note, this.aside});

  final PostPage load;

  /// What to say when there is nothing.
  final String Function(FeedTimeline first) empty;

  /// Rows above the posts (they stay while the list loads or fails).
  final List<Widget> header;

  /// A line under the header about the list itself, once it is in.
  final Widget? Function(FeedTimeline first)? note;

  /// Something else to look at, after the first few posts (or after the last, when there are fewer).
  final Widget? aside;

  /// Shown instead of everything until the member connects their feed.
  final Widget Function(Future<void> Function() reload)? notLinked;

  @override
  State<PostList> createState() => PostListState();
}

class PostListState extends State<PostList> {
  FeedTimeline? _first;
  List<FeedStatus> _items = const [];

  /// Just written: on top until the server's list has them (the feed adds new posts a moment later).
  final List<FeedStatus> _fresh = [];
  /// Post id -> less | more (For you).
  final Map<String, String?> _feedback = {};
  String? _next;
  Object? _error;
  Object? _moreError;
  bool _loading = false;
  int _seq = 0;
  bool _started = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_started) return;
    _started = true;
    reload();
  }

  void addFresh(FeedStatus s) => setState(() => _fresh.insert(0, s));

  /// Starts over with another source (Home's tabs).
  void restart() {
    setState(() { _first = null; _items = const []; _fresh.clear(); _feedback.clear(); _next = null; });
    reload();
  }

  Future<void> reload() async {
    final seq = ++_seq;
    setState(() { _loading = true; _error = null; _moreError = null; });
    try {
      final page = await widget.load(null);
      if (!mounted || seq != _seq) return;
      setState(() {
        _first = page;
        _items = page.items;
        _next = page.nextMaxId;
        final known = {for (final s in page.items) s.id};
        _fresh.removeWhere((s) => known.contains(s.id));
      });
    } catch (e) {
      if (mounted && seq == _seq) setState(() => _error = e);
    } finally {
      if (mounted && seq == _seq) setState(() => _loading = false);
    }
    // A page can come back empty while there is more (posts this member does not see are dropped after paging).
    if (mounted && seq == _seq && _error == null && _items.isEmpty && _next != null) await _more();
  }

  Future<void> _more() async {
    if (_loading || _next == null) return;
    final seq = _seq;
    setState(() { _loading = true; _moreError = null; });
    try {
      final page = await widget.load(_next);
      if (!mounted || seq != _seq) return;
      setState(() {
        final known = {for (final s in _items) s.id};
        _items = [..._items, for (final s in page.items) if (!known.contains(s.id)) s];
        _next = page.nextMaxId;
      });
    } catch (e) {
      if (!mounted || seq != _seq) return;
      if (e is AgoraApiException && e.code == 'cursor_expired') return await reload(); // the list moved on: start again
      setState(() => _moreError = e);
    } finally {
      if (mounted && seq == _seq) setState(() => _loading = false);
    }
  }

  void _remove(bool Function(FeedStatus) gone) => setState(() {
    _items = [for (final s in _items) if (!gone(s)) s];
    _fresh.removeWhere(gone);
  });

  static const _asideAfter = 3;

  bool _onScroll(ScrollNotification n) {
    if (n.metrics.axis == Axis.vertical && n.metrics.extentAfter < 600 && _moreError == null) _more();
    return false;
  }

  @override
  Widget build(BuildContext context) {
    final first = _first;
    if (first != null && !first.feedLinked && widget.notLinked != null) return widget.notLinked!(reload);
    final items = [..._fresh, ..._items];
    final top = [...widget.header, if (first != null) ?widget.note?.call(first)];
    // The place of the aside: among the posts, under the "nothing yet" words, or nowhere until the first page is in.
    final asideAt = widget.aside == null || first == null ? -1
      : items.isEmpty ? 1 : items.length < _asideAfter ? items.length : _asideAfter;
    return NotificationListener<ScrollNotification>(onNotification: _onScroll, child: RefreshIndicator(
      onRefresh: reload,
      child: ListView.separated(
        physics: const AlwaysScrollableScrollPhysics(),
        itemCount: top.length + items.length + (asideAt < 0 ? 1 : 2),
        separatorBuilder: (_, i) => i < top.length ? const SizedBox.shrink() : const Divider(height: 1),
        itemBuilder: (context, i) {
          if (i < top.length) return top[i];
          var n = i - top.length;
          if (n == asideAt) {
            return Padding(key: const ValueKey('aside'), // under the last words: clear of the button
              padding: EdgeInsets.only(bottom: items.isEmpty ? 88 : 0), child: widget.aside);
          }
          if (asideAt >= 0 && n > asideAt) n--;
          if (n == items.length) return _end(items.isEmpty);
          final s = items[n];
          return PostTile(key: ValueKey(s.id), post: s, feedback: _feedback[s.id],
            onFeedback: (kind) => setState(() => _feedback[s.id] = kind),
            onRemoved: () => _remove((x) => x.id == s.id),
            onBlocked: () {
              _remove((x) => x.accountId == s.accountId);
              reload();
            });
        })));
  }

  Widget _end(bool none) {
    if (_error != null) {
      return none ? AgoraErrorState(error: _error!, onRetry: reload)
        : PartProblem(text: "Couldn't refresh the posts", error: _error!, onRetry: reload);
    }
    if (_moreError != null) return PartProblem(text: "Couldn't load more posts", error: _moreError!, onRetry: _more);
    if (_loading) {
      return const Padding(padding: EdgeInsets.all(32),
        child: Center(child: CircularProgressIndicator(semanticsLabel: 'Loading posts')));
    }
    if (_next != null) {
      return Center(child: Padding(padding: const EdgeInsets.all(12),
        child: TextButton(onPressed: _more, child: const Text('Load more posts'))));
    }
    return Padding(padding: const EdgeInsets.fromLTRB(32, 24, 32, 96), child: Text(
      none && _first != null ? widget.empty(_first!) : "You're all caught up.", textAlign: TextAlign.center));
  }
}

/// One member's posts (from a profile), as this viewer may see them.
class MemberPostsScreen extends StatelessWidget {
  const MemberPostsScreen({super.key, required this.userId, required this.name, this.own = false});

  final String userId;
  final String name;
  final bool own;

  @override
  Widget build(BuildContext context) {
    final feed = AgoraScope.of(context).agora.feed;
    return Scaffold(
      appBar: AppBar(title: Text(own ? 'My posts' : 'Posts by $name')),
      body: PostList(
        load: (c) => feed.postsOf(userId, maxId: c),
        empty: (p) => p.muted ? 'You muted $name, so their posts are hidden from you. Unmute them in Settings, Safety.'
          : !p.feedLinked ? (own ? 'Your feed is not connected. Open Home to connect it.'
              : 'Connect your feed on Home to see posts.')
          : own ? 'No posts yet. What you post on Home shows here.'
          : '$name has not posted anything you can see.'));
  }
}
