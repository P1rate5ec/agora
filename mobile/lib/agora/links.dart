import 'package:material_ui/material_ui.dart';

import 'ai/approvals_screen.dart';
import 'ai/connected_ai_screen.dart';
import 'ai/my_ai_screen.dart';
import 'ai/room_screen.dart';
import 'ai/rooms_screen.dart';
import 'ai/skill_screen.dart';
import 'ai/skills_screen.dart';
import 'api/agora_models.dart';
import 'features/assists_screen.dart';
import 'features/private/links.dart';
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
import 'securemsg/ui/home.dart';
import 'services.dart';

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
  final d = n.data;
  final chat = notificationSource(n.source) == 'chat' || n.kind.startsWith('chat.');
  if (chat) {
    final conversation = _id(d['conversation_id']) ?? _id(d['channel_id']);
    return conversation == null ? const AppLink(tab: AgoraTab.chats) : AppLink(tab: AgoraTab.chats,
      conversationId: conversation, topic: _id(d['topic']), messageId: int.tryParse('${d['message_id']}'));
  }
  final private = privateScreen(n.kind, d);
  if (private != null) return AppLink(screen: private);
  final group = _id(d['group_id']);
  final prefix = n.kind.split('.').first;
  switch (n.kind) {
    // AI: the same places as on the web; each screen says so if its feature is off.
    case 'agents.approval' || 'byoagent.draft_failed':
      return AppLink(screen: () => const ApprovalsScreen());
    case 'agents.brief' || 'agents.prescreen':
      return AppLink(screen: () => MyAiScreen(briefId: _id(d['brief_id']), prescreenId: _id(d['prescreen_id'])));
    case 'agents.room_invite':
      return AppLink(screen: () => const RoomsScreen());
    case 'agents.room_summary':
      return AppLink(screen: () => group == null ? const RoomsScreen() : RoomScreen(roomId: group));
    case 'byoagent.group_access_removed' || 'byoagent.prescreen':
      return AppLink(screen: () => const ConnectedAiScreen());
    case 'byoagent.group_access' || 'bots.installed' || 'bots.removed' when group != null:
      return AppLink(screen: () => GroupDetailScreen(groupId: group));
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
    case 'signedskills':
      final version = RegExp(r'^/signed-skills/([^/?#]+)$').firstMatch('${d['link']}')?.group(1);
      return AppLink(screen: () => version == null ? const SignedSkillsScreen(initialTab: 1)
        : SkillScreen(versionId: version));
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
    case 'securemsg': // Says only that something waits; what it is, is decided there.
      return AppLink(screen: () => const SecureMessagesScreen());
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
