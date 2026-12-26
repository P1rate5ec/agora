import 'package:material_ui/material_ui.dart';

import 'ai/approvals_screen.dart';
import 'ai/connected_ai_screen.dart';
import 'ai/my_ai_screen.dart';
import 'ai/room_screen.dart';
import 'ai/rooms_screen.dart';
import 'ai/skill_screen.dart';
import 'ai/skills_screen.dart';
import 'api/agora_models.dart';
import 'features/cold_read.dart';
import 'features/cold_read_mine.dart';
import 'features/data_finder.dart';
import 'features/front_desk.dart';
import 'features/front_desk_question.dart';
import 'features/launch_features.dart';
import 'features/missing_piece.dart';
import 'features/missing_piece_request.dart';
import 'features/paper_clubs.dart';
import 'features/paper_rooms.dart';
import 'features/second_opinion.dart';
import 'features/second_opinion_detail.dart';
import 'features/vault_screen.dart';
import 'features/web_tools.dart' show openWebPage, webToolPage;
import 'features/assists_screen.dart';
import 'features/private/links.dart';
import 'money/money_links.dart';
import 'ip/ip.dart' show ipLink;
import 'notifications_merge.dart' show notificationSource;
import 'push/push.dart' show AgoraTab;
import 'screens/group_disputes.dart' show DisputeScreen;
import 'screens/group_requests.dart';
import 'screens/group_rules.dart';
import 'screens/groups.dart';
import 'screens/post_thread.dart';
import 'screens/questions_detail.dart';
import 'screens/reputation.dart';
import 'screens/requests.dart';
import 'screens/safety.dart';
import 'screens/safety_people.dart' show FilteredRequestsScreen;
import 'screens/security.dart';
import 'screens/support.dart';
import 'securemsg/ui/home.dart';
import 'services.dart';
import 'vault/screens/recovery.dart' show VaultRecoveryPage;
import 'widgets/loader.dart' show showAgoraSnack;
import 'social/links.dart';

/// Where a notification leads: one chat, one screen, or just a tab. The same choices as the web's
/// `notificationLink` (web/src/lib/api/notifications.ts), with the exact item where the phone has a screen for it.
class AppLink {
  const AppLink({this.tab, this.screen, this.conversationId, this.topic, this.messageId, this.feature,
    this.webPath});

  final AgoraTab? tab;
  final Widget Function()? screen;
  final String? conversationId;
  final String? topic;
  final int? messageId;

  /// The module (launch_features.dart) this belongs to: nothing opens while it is off for this member.
  final String? feature;

  /// A page only the website has.
  final String? webPath;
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
  final tool = _toolLink(n.kind, d);
  if (tool != null) return tool;
  final private = privateScreen(n.kind, d);
  if (private != null) return AppLink(screen: private);
  if (moneyLink(n) case final AppLink money) return money;
  if (ipLink(n) case final AppLink link) return link;
  if (webToolPage(n.kind, d) case (:final module, :final path)) return AppLink(feature: module, webPath: path);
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
  if (prefix == 'governance') {
    final dispute = _id(d['dispute_id']);
    if (dispute != null) return AppLink(screen: () => DisputeScreen(disputeId: dispute));
    if (group != null) return AppLink(screen: () => GroupRulesScreen(groupId: group, initialTab: GroupRulesScreen.votesTab));
    return const AppLink(tab: AgoraTab.chats);
  }
  if (group != null && n.kind.startsWith('group')) {
    return AppLink(screen: () => GroupDetailScreen(groupId: group));
  }
  switch (prefix) {
    case 'assist':
      return AppLink(screen: () => const AssistsScreen());
    case 'signedskills':
      final version = RegExp(r'^/signed-skills/([^/?#]+)$').firstMatch('${d['link']}')?.group(1);
      return AppLink(screen: () => version == null ? const SignedSkillsScreen(initialTab: 1)
        : SkillScreen(versionId: version));
    case 'questions':
      final q = _id(d['question_id']);
      return q == null ? const AppLink(tab: AgoraTab.questions)
        : AppLink(screen: () => QuestionDetailScreen(questionId: q));
    case 'support' when _id(d['ticket_id']) != null:
      return AppLink(screen: () => TicketScreen(ticketId: _id(d['ticket_id'])!));
    case 'support':
      return AppLink(screen: () => const SupportScreen());
    case 'reputation':
      return AppLink(screen: () => const ReputationScreen());
    case 'security':
      return AppLink(screen: () => const SecurityScreen());
    case 'securemsg': // Says only that something waits; what it is, is decided there.
      return AppLink(screen: () => const SecureMessagesScreen());
    case 'moderation':
      return AppLink(screen: () => const SafetyScreen(initialTab: SafetyScreen.decisionsTab));
    case 'matching':
      return const AppLink(tab: AgoraTab.discover);
  }
  if (notificationSource(n.source) != 'feed') {
    // No screen for it here: the page the server names (`link`: never one of a feature that is off for this member).
    final page = _id(d['link']);
    return page != null && RegExp(r'^/[A-Za-z0-9]').hasMatch(page) && !page.contains('\\') ? AppLink(webPath: page) : null;
  }
  final post = _id(d['status_id']);
  return post == null ? const AppLink(tab: AgoraTab.home) : AppLink(screen: () => PostThreadScreen(postId: post));
}

/// Notifications of the tools that open in waves (features/): the request, question, abstract or club itself.
AppLink? _toolLink(String kind, Map<String, Object?> d) {
  final id = _id(d[switch (kind.split('.').first) {
    'missingpiece' => 'request_id', 'secondopinion' => 'escalation_id', 'frontdesk' => 'desk_id',
    'coldread' => 'submission_id', 'datafinder' => 'group_id', _ => 'club_id'}]);
  final group = _id(d['group_id']);
  AppLink to(String feature, Widget Function() screen) => AppLink(feature: feature, screen: screen);
  switch (kind) {
    case 'missingpiece.connect': // The connect request itself, not the piece it is about.
      return AppLink(screen: () => const FilteredRequestsScreen());
    case 'missingpiece.invited' when group != null:
      return AppLink(screen: () => GroupDetailScreen(groupId: group));
    case 'missingpiece.team_invite' || 'missingpiece.team_answer' || 'missingpiece.team_ask' || 'missingpiece.team_interest':
      return to(Feature.missingPiece, () => const MissingPieceScreen(initialTab: MissingPieceScreen.teamsTab));
    case 'missingpiece.replication_result' || 'missingpiece.replication_response':
      final challenge = _id(d['challenge_id']);
      return AppLink(feature: Feature.missingPiece, webPath: challenge == null ? '/replicate'
        : '/replicate/${Uri.encodeComponent(challenge)}');
    // Somebody uses this member's help or trust, or their own way back in: all on one page.
    case _ when kind.startsWith('vault.recovery_') || kind.startsWith('security.vault_recovery_'):
      return to(Feature.vault, () => const VaultRecoveryPage());
    case 'vault.shared':
      return to(Feature.vault, () => const VaultScreen(initialTab: VaultScreen.sharedTab));
    case 'frontdesk.answer':
      return to(Feature.frontDesk, () => const FrontDeskScreen(initialTab: FrontDeskScreen.askedTab));
    case 'datafinder.request':
      return to(Feature.dataFinder, () => DataFinderScreen(initialTab: DataFinderScreen.groupTab, groupId: group));
  }
  return switch (kind.split('.').first) {
    'missingpiece' => to(Feature.missingPiece, () => id == null ? const MissingPieceScreen()
      : PieceRequestScreen(requestId: id)),
    'secondopinion' => to(Feature.secondOpinion, () => id == null ? const SecondOpinionScreen()
      : OpinionScreen(opinionId: id)),
    'frontdesk' => to(Feature.frontDesk, () => switch ((id, _id(d['question_id']))) {
      (final String desk, final String question) => DeskQuestionScreen(deskId: desk, questionId: question),
      // An invitation to help is answered in the list: the desk itself opens only after a yes.
      (final String desk, null) when kind != 'frontdesk.helper' => DeskScreen(deskId: desk),
      _ => const FrontDeskScreen()}),
    'coldread' => to(Feature.coldRead, () => id == null || kind != 'coldread.reading' ? const ColdReadScreen()
      : SubmissionScreen(submissionId: id)),
    'datafinder' => to(Feature.dataFinder, () => const DataFinderScreen(initialTab: DataFinderScreen.requestsTab)),
    'vault' => to(Feature.vault, () => const VaultScreen()),
    _ when kind.startsWith('club_session_') => to(Feature.paperRooms, () => id == null
      ? const PaperRoomsScreen(initialTab: 2) : ClubScreen(clubId: id)),
    _ => null,
  };
}

/// Follows [link] from a screen inside the shell.
Future<void> openLink(BuildContext context, AppLink? link) async {
  if (link == null) return;
  if (link.feature case final String feature) {
    final on = AgoraScope.of(context).launchFeatures;
    if (!on.isOn(feature)) await on.refresh(); // It may have opened since the app started.
    if (!context.mounted) return;
    if (!on.isOn(feature)) {
      showAgoraSnack(context, "This isn't available right now.");
      return;
    }
  }
  if (link.webPath case final String path) {
    return openWebPage(context, path);
  }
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
