import 'package:material_ui/material_ui.dart';

import 'api/agora_models.dart';
import 'money/money_links.dart';
import 'ip/ip.dart' show ipLink;
import 'features/assists_screen.dart';
import 'notifications_merge.dart' show notificationSource;
import 'push/push.dart' show AgoraTab;
import 'screens/group_requests.dart';
import 'screens/groups.dart';
import 'screens/post_thread.dart';
import 'screens/questions_detail.dart';
import 'screens/requests.dart';
import 'screens/safety.dart';
import 'screens/security.dart';
import 'screens/support.dart';
import 'services.dart';
import 'social/links.dart';

/// Where a notification leads: one chat, one screen, or just a tab. The same choices as the web's
/// `notificationLink` (web/src/lib/api/notifications.ts), with the exact item where the phone has a screen for it.
class AppLink {
  const AppLink({this.tab, this.screen, this.conversationId, this.topic, this.messageId});

  final AgoraTab? tab;
  final Widget Function()? screen;
  final String? conversationId;
  final String? topic;
  final int? messageId;
}

String? _id(Object? v) => v == null || '$v'.isEmpty ? null : '$v';

/// Null: nothing to open (the row says it all).
AppLink? linkFor(AgoraNotification n) {
  if (socialLinkFor(n) case final AppLink link) return link;
  final d = n.data;
  final chat = notificationSource(n.source) == 'chat' || n.kind.startsWith('chat.');
  if (chat) {
    final conversation = _id(d['conversation_id']) ?? _id(d['channel_id']);
    return conversation == null ? const AppLink(tab: AgoraTab.chats) : AppLink(tab: AgoraTab.chats,
      conversationId: conversation, topic: _id(d['topic']), messageId: int.tryParse('${d['message_id']}'));
  }
  if (moneyLink(n) case final AppLink money) return money;
  if (ipLink(n) case final AppLink link) return link;
  final group = _id(d['group_id']);
  final prefix = n.kind.split('.').first;
  switch (n.kind) {
    case 'group_invite': // Not a member yet: the invitation is on the Groups screen.
      return AppLink(screen: () => const GroupsScreen());
    case 'group_join_request' when group != null:
      return AppLink(screen: () => JoinRequestsScreen(groupId: group));
    case 'connect_request' || 'request_accepted' || 'interview_rating_due' || 'group_interview'
        || 'group_interview_decision':
      return AppLink(screen: () => RequestsPage(initialTab: n.kind == 'connect_request' ? 0 : 2));
  }
  if (group != null && (n.kind.startsWith('group') || prefix == 'governance')) {
    return AppLink(screen: () => GroupDetailScreen(groupId: group));
  }
  switch (prefix) {
    case 'assist':
      return AppLink(screen: () => const AssistsScreen());
    case 'questions':
      final q = _id(d['question_id']);
      return q == null ? const AppLink(tab: AgoraTab.questions)
        : AppLink(screen: () => QuestionDetailScreen(questionId: q));
    case 'support' when _id(d['ticket_id']) != null:
      return AppLink(screen: () => TicketScreen(ticketId: _id(d['ticket_id'])!));
    case 'support':
      return AppLink(screen: () => const SupportScreen());
    case 'security':
      return AppLink(screen: () => const SecurityScreen());
    case 'moderation':
      return AppLink(screen: () => const SafetyScreen(initialTab: SafetyScreen.decisionsTab));
    case 'matching':
      return const AppLink(tab: AgoraTab.discover);
  }
  if (notificationSource(n.source) != 'feed') return null;
  final post = _id(d['status_id']);
  return post == null ? const AppLink(tab: AgoraTab.home) : AppLink(screen: () => PostThreadScreen(postId: post));
}

/// Follows [link] from a screen inside the shell.
Future<void> openLink(BuildContext context, AppLink? link) async {
  if (link == null) return;
  final screen = link.screen;
  if (screen != null) {
    await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => screen()));
    return;
  }
  final push = AgoraScope.of(context).push;
  if (link.conversationId != null) {
    push.openChat(link.conversationId, topic: link.topic, messageId: link.messageId);
  } else if (link.tab case final AgoraTab tab) {
    push.openTab(tab);
  }
}
