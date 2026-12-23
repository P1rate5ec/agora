import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../api/mastodon.dart';
import '../links.dart';
import '../notifications_merge.dart';
import '../push/push.dart';
import '../services.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';

/// Notifications from Agora, chat and the feed in one list, newest first; older ones load as the reader nears
/// the end.
class NotificationsScreen extends StatefulWidget {
  const NotificationsScreen({super.key});

  @override
  State<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends State<NotificationsScreen> {
  List<AgoraNotification>? _items;
  List<MastodonNotification> _feed = const [];

  /// Marked read here; the server's own answer follows with the next refresh.
  final Set<String> _read = {};
  String? _next;
  Object? _error;
  Object? _moreError;
  bool _loading = false;
  int _seq = 0;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_items == null && _error == null && !_loading) _reload();
  }

  Future<void> _reload() async {
    final s = AgoraScope.of(context);
    final seq = ++_seq;
    setState(() { _loading = true; _error = null; _moreError = null; });
    try {
      final page = await s.agora.notifications();
      var feed = const <MastodonNotification>[];
      if (!page.items.any((n) => notificationSource(n.source) == 'feed')) {
        try {
          feed = await s.mastodon.notifications();
        } catch (_) {
          // The feed is unreachable: show ours only.
        }
      }
      if (!mounted || seq != _seq) return;
      setState(() { _items = page.items; _feed = feed; _next = page.nextBefore; _read.clear(); });
    } catch (e) {
      if (mounted && seq == _seq) setState(() => _error = e);
    } finally {
      if (mounted && seq == _seq) setState(() => _loading = false);
    }
  }

  Future<void> _more() async {
    final from = _next;
    if (_loading || from == null) return;
    final seq = _seq;
    setState(() { _loading = true; _moreError = null; });
    try {
      final page = await AgoraScope.of(context).agora.notifications(before: from);
      if (!mounted || seq != _seq) return;
      setState(() {
        final known = {for (final n in _items!) n.id};
        _items = [..._items!, for (final n in page.items) if (!known.contains(n.id)) n];
        _next = page.nextBefore == from ? null : page.nextBefore; // never ask for the same page for ever
      });
    } catch (e) {
      if (mounted && seq == _seq) setState(() => _moreError = e);
    } finally {
      if (mounted && seq == _seq) setState(() => _loading = false);
    }
  }

  Future<void> _markAll() async {
    try {
      await AgoraScope.of(context).agora.markAllRead();
      if (mounted) setState(() => _read.addAll([for (final n in _items ?? const <AgoraNotification>[]) n.id]));
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: 'mark them read');
    }
  }

  Future<void> _open(MergedNotification n) async {
    final s = AgoraScope.of(context);
    // What it is about opens at once; reading it must never wait for, or fail with, the mark.
    if (n.agoraId case final String id when !_isRead(n)) {
      unawaited(s.agora.markRead(id).then((_) {
        if (mounted) setState(() => _read.add(id));
      }).catchError((Object _) {}));
    }
    if (n.item case final item?) {
      await openLink(context, linkFor(item));
    } else if (n.source == 'feed') {
      s.push.openTab(AgoraTab.home);
    }
  }

  bool _isRead(MergedNotification n) => n.read || _read.contains(n.agoraId);

  /// The rows so far. While older pages are still to come, feed rows older than the last one loaded wait their turn.
  List<MergedNotification> get _rows {
    final items = _items!;
    final last = _next == null || items.isEmpty ? null : items.last.createdAt;
    return mergeNotifications(items, last == null ? _feed
      : [for (final n in _feed) if (n.createdAt?.isBefore(last) != true) n]);
  }

  bool _onScroll(ScrollNotification n) {
    if (n.metrics.extentAfter < 600 && _moreError == null) _more();
    return false;
  }

  @override
  Widget build(BuildContext context) {
    if (_items == null) {
      return _error != null ? AgoraErrorState(error: _error!, onRetry: _reload)
        : const Center(child: CircularProgressIndicator(semanticsLabel: 'Loading'));
    }
    final rows = _rows;
    return NotificationListener<ScrollNotification>(onNotification: _onScroll, child: RefreshIndicator(
      onRefresh: _reload,
      child: rows.isEmpty && _next == null && _error == null ? emptyList('Nothing new.') : ListView.builder(
        physics: const AlwaysScrollableScrollPhysics(),
        itemCount: rows.length + 2,
        itemBuilder: (context, i) {
          if (i == 0) return _top();
          if (i == rows.length + 1) return _end();
          final n = rows[i - 1];
          final read = _isRead(n);
          return ListTile(
            leading: AgoraGlyph(switch (n.source) {
              'feed' => 'voice',
              'chat' => 'talk',
              _ => 'bell',
            }),
            title: Text(n.title, semanticsLabel: read ? null : 'Unread: ${n.title}',
              style: read ? null : const TextStyle(fontWeight: FontWeight.bold)),
            subtitle: n.body.isEmpty ? null : Text(n.body, maxLines: 2, overflow: TextOverflow.ellipsis),
            onTap: () => _open(n));
        })));
  }

  Widget _top() => Column(children: [
    if (_error != null) PartProblem(text: "Couldn't refresh your notifications", error: _error!, onRetry: _reload),
    Align(alignment: AlignmentDirectional.centerEnd,
      child: TextButton(onPressed: _markAll, child: const Text('Mark all read'))),
  ]);

  Widget _end() {
    if (_moreError != null) {
      return PartProblem(text: "Couldn't load older notifications", error: _moreError!, onRetry: _more);
    }
    if (_next == null) return const SizedBox(height: 24);
    return Padding(padding: const EdgeInsets.all(12), child: Center(child: _loading
      ? const CircularProgressIndicator(semanticsLabel: 'Loading older notifications')
      : TextButton(onPressed: _more, child: const Text('Load older notifications'))));
  }
}
