import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/mastodon.dart';
import '../links.dart';
import '../notifications_merge.dart';
import '../push/push.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/agora_glyph.dart';

/// Notifications from Agora, Zulip and Mastodon in one list.
class NotificationsScreen extends StatelessWidget {
  const NotificationsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final s = AgoraScope.of(context);
    Future<List<MergedNotification>> load() async {
      final page = await s.agora.notifications();
      List<MastodonNotification> masto = const [];
      if (!page.items.any((n) => notificationSource(n.source) == 'feed')) {
        try {
          masto = await s.mastodon.notifications();
        } catch (_) {
          // Mastodon unreachable: show ours only.
        }
      }
      return mergeNotifications(page.items, masto);
    }

    return AgoraLoader<List<MergedNotification>>(
      load: load,
      builder: (context, items, reload) {
        if (items.isEmpty) return emptyList('Nothing new.');
        return ListView.builder(
          itemCount: items.length + 1,
          itemBuilder: (context, i) {
            if (i == 0) {
              return Align(alignment: Alignment.centerRight, child: TextButton(
                onPressed: () async {
                  try {
                    await s.agora.markAllRead();
                  } catch (e) {
                    if (context.mounted) showAgoraError(context, e, doing: 'mark them read');
                  }
                  await reload();
                },
                child: const Text('Mark all read')));
            }
            final n = items[i - 1];
            return ListTile(
              leading: AgoraGlyph(switch (n.source) {
                'feed' => 'voice',
                'chat' => 'talk',
                _ => 'bell',
              }),
              title: Text(n.title,
                style: n.read ? null : const TextStyle(fontWeight: FontWeight.bold)),
              subtitle: n.body.isEmpty ? null : Text(n.body, maxLines: 2, overflow: TextOverflow.ellipsis),
              onTap: () async {
                // What it is about opens at once; reading it must never wait for, or fail with, the mark.
                final item = n.item;
                if (n.agoraId != null && !n.read) {
                  unawaited(s.agora.markRead(n.agoraId!).then((_) => reload()).catchError((Object _) {}));
                }
                if (item != null) {
                  await openLink(context, linkFor(item));
                } else if (n.source == 'feed') {
                  s.push.openTab(AgoraTab.home);
                }
              });
          });
      });
  }
}
