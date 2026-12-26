import 'package:flutter/foundation.dart' show TargetPlatform, defaultTargetPlatform;

import 'account_controls.dart';
import 'agora_models.dart';
import 'avatars.dart';
import 'care.dart';
import 'dead_ends.dart';
import 'feed.dart';
import 'governance.dart';
import 'group_admin.dart';
import 'json_http.dart';
import 'matching.dart';
import 'mvp_models.dart';
import 'papers.dart';
import 'questions.dart';
import 'reputation.dart';

/// Client for our FastAPI services, mounted under `/v1`.
///
/// Routes mirror `services/agora/modules/<name>/router.py` as of 2026-12-05.
/// What the server's store-rule guard reads (payments/webonly.py, escrow/compliance.py): a payment page is never
/// opened for the phone app, which says so on every request.
String get agoraClientName => switch (defaultTargetPlatform) {
  TargetPlatform.iOS => 'ios', TargetPlatform.android => 'android', _ => 'mobile' };

class AgoraClient {
  AgoraClient(this.http) {
    http.headers['X-Agora-Client'] = agoraClientName;
  }

  final JsonHttp http;

  static const _v = '/v1';

  /// Questions forum (`/v1/questions`, api/questions.dart).
  late final QuestionsClient questions = QuestionsClient(http);

  /// Search, safety, sessions, support and group discovery (api/care.dart).
  late final CareClient care = CareClient(http);

  /// Sign-in methods, privacy switches, quiet people, contact and delivery settings (api/account_controls.dart).
  late final AccountControlsClient controls = AccountControlsClient(http);

  /// Running a group: members, join requests, links, settings (api/group_admin.dart).
  late final GroupAdminClient groupAdmin = GroupAdminClient(http);

  /// Posts, replies, likes, reposts, saves and photos (api/feed.dart).
  late final FeedClient feed = FeedClient(http);

  /// Matching questions, co-author recognition and known colleagues (api/matching.dart).
  late final MatchingClient matching = MatchingClient(http);

  /// Built avatars and profile pictures (api/avatars.dart).
  late final AvatarsClient avatars = AvatarsClient(http);

  /// A member's published papers and their researcher id (api/papers.dart).
  late final PapersClient papers = PapersClient(http);

  /// Standing earned by real work, and who may see it (api/reputation.dart).
  late final ReputationClient reputation = ReputationClient(http);

  /// Group rules, votes and disputes (api/governance.dart).
  late final GovernanceClient governance = GovernanceClient(http);

  /// Ideas that did not work out (api/dead_ends.dart).
  late final DeadEndsClient deadEnds = DeadEndsClient(http);

  // ---- account ----------------------------------------------------------

  Future<AgoraAccount> me() async =>
    AgoraAccount.fromJson(obj(await http.get('$_v/account/me')));

  /// One-time sign-up age check. The server keeps only the outcome, never the date.
  /// Screens use `AdmissionClient.join` (admission.dart), which also carries the invite and the terms.
  Future<void> confirmAge(DateTime birthDate) =>
    http.post('$_v/account/confirm-age', body: {'birth_date': birthDateString(birthDate)});

  /// The member's own chat account for the Chats tab (`POST /v1/chat/session`, never cached).
  Future<ChatSession> chatSession() async =>
    ChatSession.fromJson(obj(await http.post('$_v/chat/session')));

  /// The member's chats (`GET /v1/chat/conversations`), without their messages.
  Future<List<ChatConversation>> chatConversations() async => [
    for (final c in objList(obj(await http.get('$_v/chat/conversations'))['conversations']))
      ChatConversation.fromJson(c)];

  Future<Json> exportMyData() async => obj(await http.post('$_v/account/export'));

  /// Schedules deletion: the account is switched off now and erased after the
  /// grace period (30 days) unless the member keeps it. Returns the erase date.
  Future<DateTime?> deleteAccount() async =>
    date(obj(await http.delete('$_v/account/me'))['deletion_scheduled_at']);

  /// Keeps an account that was switched off or scheduled for deletion.
  /// `cancel-deletion` when a deletion is scheduled, else `reactivate`.
  Future<void> keepAccount({required bool deletionScheduled}) =>
    http.post(deletionScheduled ? '$_v/account/me/cancel-deletion' : '$_v/account/reactivate');

  /// Feed link status (`GET /v1/account/feed/link`): `{linked: bool, ...}`.
  Future<bool> feedLinked() async => boolean(obj(await http.get('$_v/account/feed/link'))['linked']);

  /// Starts connecting the member's feed; returns the address to open in the browser.
  Future<Uri> startFeedLink() async =>
    Uri.parse(str(obj(await http.post('$_v/account/feed/link'))['authorize_url']));

  // ---- security ---------------------------------------------------------

  /// Ends what the server can end of this member's sessions everywhere, and says what it could not.
  Future<SignOutResult> signOutEverywhere() async =>
    SignOutResult.fromJson(obj(await http.post('$_v/security/sign-out-everywhere')));

  // ---- profile ----------------------------------------------------------

  Future<Map<String, List<String>>> taxonomy() async {
    final j = obj(await http.get('$_v/profile/taxonomy'));
    return {for (final e in j.entries) e.key: strList(e.value)};
  }

  Future<AgoraProfile> myProfile() async =>
    AgoraProfile.fromJson(obj(await http.get('$_v/profile/me')));

  Future<AgoraProfile> updateProfile(ProfileUpdate update) async =>
    AgoraProfile.fromJson(obj(await http.patch('$_v/profile/me', body: update.toJson())));

  Future<AgoraProfile> profileOf(String userId) async =>
    AgoraProfile.fromJson(obj(await http.get('$_v/profile/${Uri.encodeComponent(userId)}')));

  Future<OnboardingState> onboarding() async =>
    OnboardingState.fromJson(obj(await http.get('$_v/profile/onboarding')));

  /// Saves one onboarding step (`basics`, `research`, `goals`, `open`, `links`).
  /// The member's saved profile as each kind of viewer sees it; null for one who sees nothing.
  Future<Map<String, AgoraProfile?>> profilePreview() async => {
    for (final a in objList(obj(await http.post('$_v/profile/onboarding/preview', body: const <String, Object?>{}))['audiences']))
      str(a['audience']): a['profile'] is Map ? AgoraProfile.fromJson(obj(a['profile'])) : null};

  Future<OnboardingState> saveOnboardingStep(String step, ProfileUpdate data,
      {bool skip = false}) async {
    final j = obj(await http.put('$_v/profile/onboarding',
      body: {'step': step, 'data': data.toJson(), 'skip': skip}));
    // profile/service.py save_step returns the onboarding state; a profile
    // wrapping it is accepted too in case that changes.
    return OnboardingState.fromJson(j['onboarding'] is Map ? obj(j['onboarding']) : j);
  }

  /// The member is done: they enter the app, whatever they left blank.
  Future<OnboardingState> finishOnboarding() async =>
    OnboardingState.fromJson(obj(await http.post('$_v/profile/onboarding/finish')));

  /// "I'll finish this later": what is saved stays, and the app shows a reminder instead of these steps.
  Future<OnboardingState> finishOnboardingLater() async =>
    OnboardingState.fromJson(obj(await http.post('$_v/profile/onboarding/later')));

  // ---- matching ---------------------------------------------------------

  Future<List<MatchSuggestion>> suggestions({int limit = 10}) async {
    final j = obj(await http.get('$_v/matching/suggestions', query: {'limit': limit}));
    return [for (final i in objList(j['items'])) MatchSuggestion.fromJson(i)];
  }

  Future<void> saveSuggestion(String userId) =>
    http.post('$_v/matching/suggestions/${Uri.encodeComponent(userId)}/save');

  Future<void> skipSuggestion(String userId) =>
    http.post('$_v/matching/suggestions/${Uri.encodeComponent(userId)}/skip');

  Future<List<MatchSuggestion>> saved() async {
    final j = obj(await http.get('$_v/matching/saved'));
    return [for (final i in objList(j['items'])) MatchSuggestion.fromJson(i)];
  }

  // ---- requests ---------------------------------------------------------

  Future<ConnectRequest> sendRequest(String toUserId,
      {String note = '', DateTime? proposedTime}) async =>
    ConnectRequest.fromJson(obj(await http.post('$_v/requests', body: {
      'to_user_id': toUserId,
      'note': note,
      if (proposedTime != null) 'proposed_time': proposedTime.toUtc().toIso8601String(),
    })));

  Future<List<ConnectRequest>> incomingRequests() async =>
    [for (final r in objList(await http.get('$_v/requests/incoming'))) ConnectRequest.fromJson(r)];

  Future<List<ConnectRequest>> outgoingRequests() async =>
    [for (final r in objList(await http.get('$_v/requests/outgoing'))) ConnectRequest.fromJson(r)];

  Future<List<String>> connections() async =>
    strList(await http.get('$_v/requests/connections'));

  /// Returns the interview (Zulip DM conversation id, Jitsi link, rating due date).
  /// The server takes no note on accept/decline (requests/router.py).
  Future<AcceptResult> acceptRequest(String id) async =>
    AcceptResult.fromJson(obj(await http.post('$_v/requests/$id/accept')));

  /// [note] is private unless [shareNote]: then the sender sees it with the decline.
  Future<void> declineRequest(String id, {String note = '', bool shareNote = false}) =>
    http.post('$_v/requests/$id/decline', body: {'note': note, 'share_note': shareNote});

  /// Interviews this member takes part in, newest first (works on any of their devices).
  Future<List<Interview>> interviews() async =>
    [for (final i in objList(await http.get('$_v/requests/interviews'))) Interview.fromJson(i)];

  Future<void> withdrawRequest(String id) => http.post('$_v/requests/$id/withdraw');

  Future<void> rateInterview(String interviewId, {required bool goodFit, String note = ''}) =>
    http.post('$_v/requests/interviews/$interviewId/rate',
      body: {'good_fit': goodFit, 'note': note});

  Future<void> removeConnection(String userId) =>
    http.delete('$_v/requests/connections/${Uri.encodeComponent(userId)}');

  // ---- notifications ----------------------------------------------------

  Future<NotificationPage> notifications({bool unreadOnly = false, int limit = 30,
      String? before}) async =>
    NotificationPage.fromJson(obj(await http.get('$_v/notifications', query: {
      'unread_only': unreadOnly, 'limit': limit, 'before': before})));

  /// Unread messages in all chats together.
  Future<int> unreadChats() async => integer(obj(await http.get('$_v/chat/unread'))['total']);

  Future<int> unreadCount() async =>
    integer(obj(await http.get('$_v/notifications/unread-count'))['unread_count']);

  /// Marks it read and returns it whole (`data` says what it is about), or null from an older server.
  Future<AgoraNotification?> markRead(String id) async {
    final j = await http.post('$_v/notifications/${Uri.encodeComponent(id)}/read');
    return j is Map && j['id'] != null ? AgoraNotification.fromJson(obj(j)) : null;
  }

  Future<void> markAllRead() => http.post('$_v/notifications/read-all');

  /// Registers this device for Agora push. `platform` is `ios` or `android`.
  /// TODO(reconcile): needs our own FCM/APNs keys (docs/NEEDS_HUMAN.md).
  Future<void> registerDevice({required String platform, required String token,
      String appVersion = ''}) =>
    http.post('$_v/notifications/devices',
      body: {'platform': platform, 'token': token, 'app_version': appVersion});

  Future<void> unregisterDevice(String token) =>
    http.delete('$_v/notifications/devices', query: {'token': token});

  Future<NotificationPrefs> notificationPrefs() async =>
    NotificationPrefs.fromJson(obj(await http.get('$_v/notifications/preferences')));

  /// `kinds` maps a kind or prefix (`chat`, `feed`, `*`) to the channels to change.
  Future<NotificationPrefs> updateNotificationPrefs({Map<String, KindFlags>? kinds,
      String? quietStart, String? quietEnd, bool clearQuiet = false, bool? pushIncludeBody}) async =>
    NotificationPrefs.fromJson(obj(await http.put('$_v/notifications/preferences', body: {
      'kinds': ?kinds,
      'quiet_start': ?quietStart, 'quiet_end': ?quietEnd,
      'clear_quiet': clearQuiet, 'push_include_body': ?pushIncludeBody,
    })));

  // ---- groups -----------------------------------------------------------

  Future<List<AgoraGroup>> myGroups() async =>
    [for (final g in objList(await http.get('$_v/groups'))) AgoraGroup.fromJson(g)];

  Future<AgoraGroup> group(String id) async =>
    AgoraGroup.fromJson(obj(await http.get('$_v/groups/$id')));

  Future<AgoraGroup> createGroup({required String name, String description = '',
      String kind = 'study', List<String> memberIds = const [], bool public = false}) async =>
    AgoraGroup.fromJson(obj(await http.post('$_v/groups', body: {
      'name': name, 'description': description, 'kind': kind, 'member_ids': memberIds,
      // Public = listed in Find groups; joining still needs an admin's yes. Private is the default.
      'visibility': public ? 'public' : 'private'})));

  Future<List<GroupMember>> groupMembers(String id) async =>
    [for (final m in objList(await http.get('$_v/groups/$id/members'))) GroupMember.fromJson(m)];

  /// Admins only. `policy` is one of [groupAiPolicies].
  Future<void> setGroupAiPolicy(String id, String policy) =>
    http.put('$_v/groups/$id/ai-policy', body: {'ai_policy': policy,
      // The server wants "AI may post" confirmed; the screen asks first (groups/router.py).
      if (policy == 'post') 'confirm_post': true});

  Future<List<GroupBot>> groupBots(String groupId) async =>
    [for (final b in objList(await http.get('$_v/bots/groups/$groupId'))) GroupBot.fromJson(b)];

  /// `POST /bots/{id}/dm`: Agora opens (or returns) a DM of me + the bot + its bridge bot (members cannot start
  /// DMs in the chat engine). Returns the conversation id (`dm:<ids>`); the DM then shows up in Chats.
  Future<String> openBotDm(String botId) async =>
    str(obj(await http.post('$_v/bots/${Uri.encodeComponent(botId)}/dm'))['conversation_id']);

  /// Group assistant (agents/router.py `POST /agents/groups/{id}/ask`).
  /// Answer goes only to the caller unless [post] is true.
  Future<AssistantAnswer> askGroupAssistant(String groupId, String text,
      {String? topic, bool post = false}) async =>
    AssistantAnswer.fromJson(obj(await http.post('$_v/agents/groups/$groupId/ask',
      body: {'text': text, 'topic': ?topic, 'post': post})));

  /// "summarize" is a built-in assistant command (agents/assistant.py).
  Future<AssistantAnswer> summariseGroup(String groupId, {String? topic}) =>
    askGroupAssistant(groupId, 'summarize', topic: topic);

  Future<void> leaveGroup(String id) => http.post('$_v/groups/$id/leave');

  Future<List<Json>> myGroupInvites() async => objList(await http.get('$_v/groups/invites/mine'));

  Future<void> acceptGroupInvite(String inviteId) =>
    http.post('$_v/groups/invites/$inviteId/accept');

  Future<void> declineGroupInvite(String inviteId) =>
    http.post('$_v/groups/invites/$inviteId/decline');

  // ---- moderation (block / report on every profile) -----------------------

  Future<void> block(String userId) =>
    http.post('$_v/moderation/blocks/${Uri.encodeComponent(userId)}');

  Future<void> unblock(String userId) =>
    http.delete('$_v/moderation/blocks/${Uri.encodeComponent(userId)}');

  Future<List<String>> myBlocks() async {
    final j = await http.get('$_v/moderation/blocks');
    if (j is List) return [for (final b in j) b is Map ? str(b['blocked_id'] ?? b['user_id']) : '$b'];
    return strList(obj(j)['items']);
  }

  Future<ModerationPolicy> moderationPolicy() async =>
    ModerationPolicy.fromJson(obj(await http.get('$_v/moderation/policy')));

  Future<void> report({required String kind, required String targetId,
      required String reason, String details = '', String? targetUserId}) =>
    http.post('$_v/moderation/reports', body: {
      'kind': kind, 'target_id': targetId, 'reason': reason, 'details': details,
      'target_user_id': ?targetUserId,
    });

  // ---- AI settings ----------------------------------------------------

  Future<AgentSettings> agentSettings() async =>
    AgentSettings.fromJson(obj(await http.get('$_v/agents/settings')));

  Future<AgentSettings> updateAgentSettings({bool? aiOptIn, bool? allowPrescreen,
      bool? allowRooms}) async =>
    AgentSettings.fromJson(obj(await http.put('$_v/agents/settings', body: {
      'ai_opt_in': ?aiOptIn, 'allow_prescreen': ?allowPrescreen, 'allow_rooms': ?allowRooms})));

  /// Per-field visibility (`PATCH /profile/me {visibility: {field: level}}`).
  Future<void> setVisibility(Map<String, String> visibility) =>
    http.patch('$_v/profile/me', body: {'visibility': visibility});

  // ---- feed helpers (our API, beside Mastodon) ----------------------------

  /// Follow a matched person on Mastodon in one tap, via our feed module.
  Future<void> followOnFeed(String userId) => http.post('$_v/feed/follow/${Uri.encodeComponent(userId)}');

  Future<void> unfollowOnFeed(String userId) => http.delete('$_v/feed/follow/${Uri.encodeComponent(userId)}');

  Future<bool> followState(String userId) async {
    final j = obj(await http.get('$_v/feed/follow/${Uri.encodeComponent(userId)}'));
    if (j['following'] is! bool) throw const FormatException('no follow state');
    return j['following'] == true;
  }
}
