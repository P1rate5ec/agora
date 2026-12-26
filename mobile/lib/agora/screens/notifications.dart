import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../api/mastodon.dart';
import '../links.dart';
import '../notif_words.dart';
import '../notifications_merge.dart';
import '../push/push.dart';
import '../services.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';

/// The web's filters over what is loaded (web/src/components/notifications/notifKinds.ts).
enum NotifFilter {
  all('All'), mentions('Mentions'), requests('Requests'), groups('Groups');

  const NotifFilter(this.label);

  final String label;

  bool keeps(MergedNotification n) {
    final kind = n.item?.kind ?? '';
    return switch (this) {
      all => true,
      mentions => kind.contains('mention'),
      requests => notifRow(kind)?.category == 'requests' || RegExp(r'_request$|\.request$|invite').hasMatch(kind),
      groups => kind.startsWith('group') || kind.startsWith('club_') || kind.startsWith('governance.')
        || n.item?.data['group_id'] is String,
    };
  }
}

/// "Today", "This week" (the six days before) or "Earlier".
String notifDay(DateTime? t, DateTime now) {
  final start = DateTime(now.year, now.month, now.day);
  final at = t?.toLocal();
  return at == null || at.isBefore(start.subtract(const Duration(days: 6))) ? 'Earlier'
    : at.isBefore(start) ? 'This week' : 'Today';
}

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
  NotifFilter _filter = NotifFilter.all;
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
    final all = _rows;
    final now = DateTime.now();
    final rows = <Object>[]; // a heading (String) or a notification
    String? day;
    for (final n in all) {
      if (!_filter.keeps(n)) continue;
      final d = notifDay(n.createdAt, now);
      if (d != day) rows.add(day = d);
      rows.add(n);
    }
    return NotificationListener<ScrollNotification>(onNotification: _onScroll, child: RefreshIndicator(
      onRefresh: _reload,
      child: all.isEmpty && _next == null && _error == null ? emptyList('Nothing new.') : ListView.builder(
        physics: const AlwaysScrollableScrollPhysics(),
        itemCount: rows.length + 2,
        itemBuilder: (context, i) => i == 0 ? _top(empty: rows.isEmpty) : i == rows.length + 1 ? _end()
          : switch (rows[i - 1]) {
              final MergedNotification n => _row(n),
              final Object heading => SectionTitle('$heading'),
            })));
  }

  Widget _row(MergedNotification n) {
    final read = _isRead(n);
    return ListTile(
      leading: AgoraGlyph(notifGlyph(n.item?.kind ?? '', n.source)),
      title: Text(n.title, semanticsLabel: read ? null : 'Unread: ${n.title}',
        style: read ? null : const TextStyle(fontWeight: FontWeight.bold)),
      subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (n.body.isNotEmpty) Text(n.body, maxLines: 2, overflow: TextOverflow.ellipsis),
        if (n.createdAt != null) Text(agoWords(n.createdAt), style: Theme.of(context).textTheme.bodySmall),
      ]),
      onTap: () => _open(n));
  }

  Widget _top({required bool empty}) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    if (_error != null) PartProblem(text: "Couldn't refresh your notifications", error: _error!, onRetry: _reload),
    Padding(padding: const EdgeInsets.fromLTRB(16, 8, 8, 0), child: Wrap(spacing: 8, runSpacing: 4,
      crossAxisAlignment: WrapCrossAlignment.center, children: [
        for (final f in NotifFilter.values) ChoiceChip(key: Key('notif-${f.name}'), label: Text(f.label),
          selected: _filter == f, onSelected: (_) => setState(() => _filter = f)),
        TextButton(onPressed: _markAll, child: const Text('Mark all read')),
      ])),
    if (empty) HelpText(_next == null ? 'Nothing here.' : 'Nothing here among the latest ones.'),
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
