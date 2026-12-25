/// Typed models for the Agora API (`services/agora/modules/*/router.py`).
///
/// Field names follow the routers as read on 2026-12-05; readers are tolerant
/// of missing keys because the backend is being written in parallel.
library;

import 'json_http.dart';

/// The `terms` part of `GET /v1/account/me` (account/terms.py `status`).
class TermsState {
  const TermsState({this.version, this.needed = false, this.required = false, this.acceptedBefore = false});

  factory TermsState.fromJson(Json j) => TermsState(version: strOrNull(j['version']),
    needed: boolean(j['needs_acceptance']), required: boolean(j['required']),
    acceptedBefore: boolean(j['accepted_before']));

  /// The version of the Terms and Privacy policy in force; null from a server that does not record it.
  final String? version;
  final bool needed;
  final bool required;

  /// An earlier version was accepted, so this one is a change.
  final bool acceptedBefore;

  bool get asks => version != null && needed;
}

/// `GET /v1/account/me`
class AgoraAccount {
  const AgoraAccount({
    required this.userId,
    required this.displayName,
    this.email,
    this.orcid,
    this.status = 'active',
    this.adultConfirmed = false,
    this.ageChecked = false,
    this.isAgent = false,
    this.zulipUserId,
    this.mastodonAccountId,
    this.provisioning = const {},
    this.deactivatedAt,
    this.deletionScheduledAt,
    this.ageHold = false,
    this.terms = const TermsState(),
  });

  factory AgoraAccount.fromJson(Json j) => AgoraAccount(
    userId: str(j['user_id']),
    displayName: str(j['display_name']),
    email: strOrNull(j['email']),
    orcid: strOrNull(j['orcid']),
    status: str(j['status'], 'active'),
    adultConfirmed: boolean(j['adult_confirmed']),
    ageChecked: boolean(j['age_checked']) || boolean(j['adult_confirmed']),
    isAgent: boolean(j['is_agent']),
    zulipUserId: strOrNull(j['zulip_user_id']),
    mastodonAccountId: strOrNull(j['mastodon_account_id']),
    provisioning: {
      for (final e in obj(j['provisioning']).entries) e.key: str(e.value)},
    deactivatedAt: date(j['deactivated_at']),
    deletionScheduledAt: date(j['deletion_scheduled_at']),
    ageHold: boolean(j['age_hold']),
    terms: TermsState.fromJson(obj(j['terms'])),
  );

  final TermsState terms;
  final String userId;
  final String displayName;
  final String? email;
  final String? orcid;
  final String status;
  /// 18 or older: may use paid, payment, escrow and contract features.
  final bool adultConfirmed;
  /// Passed the one-time sign-up age check.
  final bool ageChecked;
  final bool isAgent;
  final String? zulipUserId;
  final String? mastodonAccountId;
  final Map<String, String> provisioning;

  /// Set while the member has switched their account off (account/lifecycle.py).
  final DateTime? deactivatedAt;

  /// Set when the member asked for deletion: the day the account is erased
  /// unless they keep it before then.
  final DateTime? deletionScheduledAt;

  /// The account is paused by Agora (account/agehold.py). No reason is shown.
  final bool ageHold;

  /// Switched off by the member: only "keep my account" works until then.
  bool get isDeactivated => status == 'deactivated' || deactivatedAt != null || deletionScheduledAt != null;
}

/// One onboarding step from `GET /v1/profile/onboarding`.
class OnboardingStep {
  const OnboardingStep({required this.step, this.complete = false,
    this.skipped = false, this.optional = false});

  factory OnboardingStep.fromJson(Json j) => OnboardingStep(
    step: str(j['step']), complete: boolean(j['complete']),
    skipped: boolean(j['skipped']), optional: boolean(j['optional']));

  final String step;
  final bool complete;
  final bool skipped;
  final bool optional;
}

class OnboardingState {
  const OnboardingState({this.steps = const [], this.nextStep,
    this.completed = false, this.completeness = 0, bool? needsOnboarding, this.deferred = false})
    : needsOnboarding = needsOnboarding ?? !completed;

  factory OnboardingState.fromJson(Json j) => OnboardingState(
    steps: [for (final s in objList(j['steps'])) OnboardingStep.fromJson(s)],
    nextStep: strOrNull(j['next_step']),
    completed: boolean(j['completed']),
    completeness: number(j['completeness']),
    needsOnboarding: j['needs_onboarding'] is bool ? j['needs_onboarding'] as bool : null,
    deferred: boolean(j['deferred']));

  /// Step order as defined in profile/service.py STEPS.
  static const allSteps = ['basics', 'research', 'goals', 'open', 'links'];

  final List<OnboardingStep> steps;
  final String? nextStep;
  final bool completed;
  final double completeness;

  /// Whether to send the member to these steps: false once they finished or chose to finish later. From an older
  /// server that does not say, it is simply "not completed".
  final bool needsOnboarding;

  /// The member chose "I'll finish this later" and has not finished since.
  final bool deferred;
}

/// A research profile (own full view or another user's visible view).
class AgoraProfile {
  const AgoraProfile({
    required this.userId,
    this.displayName = '',
    this.bio = '',
    this.fields = const [],
    this.methods = const [],
    this.topics = const [],
    this.careerStage,
    this.goals = const [],
    this.languages = const [],
    this.timezone,
    this.openQuestions = const [],
    this.availability,
    this.links = const {},
    this.visibility = const {},
    this.onboarding,
  });

  factory AgoraProfile.fromJson(Json j) => AgoraProfile(
    userId: str(j['user_id']),
    displayName: str(j['display_name']),
    bio: str(j['bio']),
    fields: strList(j['fields']),
    methods: strList(j['methods']),
    topics: strList(j['topics']),
    careerStage: strOrNull(j['career_stage']),
    goals: strList(j['goals']),
    languages: strList(j['languages']),
    timezone: strOrNull(j['timezone']),
    openQuestions: strList(j['open_questions']),
    availability: strOrNull(j['availability']),
    links: {for (final e in obj(j['links']).entries) e.key: str(e.value)},
    visibility: {for (final e in obj(j['visibility']).entries) e.key: str(e.value)},
    onboarding: j['onboarding'] is Map
      ? OnboardingState.fromJson(obj(j['onboarding'])) : null,
  );

  final String userId;
  final String displayName;
  final String bio;
  final List<String> fields;
  final List<String> methods;
  final List<String> topics;
  final String? careerStage;
  final List<String> goals;
  final List<String> languages;
  final String? timezone;
  final List<String> openQuestions;
  final String? availability;
  final Map<String, String> links;

  /// Per-field level: public / followers / matches / private.
  final Map<String, String> visibility;
  final OnboardingState? onboarding;
}

/// Partial profile update for `PATCH /v1/profile/me` and onboarding steps.
/// Only non-null fields are sent.
class ProfileUpdate {
  const ProfileUpdate({this.displayName, this.bio, this.fields, this.methods,
    this.topics, this.careerStage, this.goals, this.languages, this.timezone,
    this.openQuestions, this.availability, this.links, this.visibility});

  final String? displayName;
  final String? bio;
  final List<String>? fields;
  final List<String>? methods;
  final List<String>? topics;
  final String? careerStage;
  final List<String>? goals;
  final List<String>? languages;
  final String? timezone;
  final List<String>? openQuestions;
  final String? availability;
  final Map<String, String>? links;
  final Map<String, String>? visibility;

  Json toJson() => {
    if (displayName != null) 'display_name': displayName,
    if (bio != null) 'bio': bio,
    if (fields != null) 'fields': fields,
    if (methods != null) 'methods': methods,
    if (topics != null) 'topics': topics,
    if (careerStage != null) 'career_stage': careerStage,
    if (goals != null) 'goals': goals,
    if (languages != null) 'languages': languages,
    if (timezone != null) 'timezone': timezone,
    if (openQuestions != null) 'open_questions': openQuestions,
    if (availability != null) 'availability': availability,
    if (links != null) 'links': links,
    if (visibility != null) 'visibility': visibility,
  };
}

/// One separate, checkable reason on a Discover card (matching/evidence.py), in the server's words.
class MatchEvidence {
  const MatchEvidence({required this.kind, required this.text});

  factory MatchEvidence.fromJson(Json j) => MatchEvidence(kind: str(j['kind']), text: str(j['text']));

  final String kind;
  final String text;
}

/// A Discover card from `GET /v1/matching/suggestions`.
class MatchSuggestion {
  const MatchSuggestion({
    required this.userId,
    required this.displayName,
    this.score = 0,
    this.why = '',
    this.fields = const [],
    this.crossField = false,
    this.sharedMethods = const [],
    this.sharedTopics = const [],
    this.headline = '',
    this.evidence = const [],
  });

  factory MatchSuggestion.fromJson(Json j) => MatchSuggestion(
    userId: str(j['user_id']),
    displayName: str(j['display_name']),
    score: number(j['score']),
    why: str(j['why']),
    fields: strList(j['fields']),
    crossField: boolean(j['cross_field']),
    sharedMethods: strList(j['shared_methods']),
    sharedTopics: strList(j['shared_topics']),
    headline: str(j['headline']),
    evidence: [for (final e in objList(j['evidence'])) if (str(e['text']).isNotEmpty) MatchEvidence.fromJson(e)],
  );

  final String userId;
  final String displayName;
  final double score;

  /// The "why you match" line.
  final String why;
  final List<String> fields;
  final bool crossField;
  final List<String> sharedMethods;
  final List<String> sharedTopics;
  final String headline;

  /// Empty unless the server has card evidence switched on.
  final List<MatchEvidence> evidence;
}

/// A connect request (`/v1/requests`).
class ConnectRequest {
  const ConnectRequest({required this.id, required this.fromUserId,
    required this.toUserId, this.note = '', this.status = 'pending',
    this.proposedTime, this.createdAt});

  factory ConnectRequest.fromJson(Json j) => ConnectRequest(
    id: str(j['id']),
    fromUserId: str(j['from_user_id']),
    toUserId: str(j['to_user_id']),
    note: str(j['note']),
    status: str(j['status'], 'pending'),
    proposedTime: date(j['proposed_time']),
    createdAt: date(j['created_at']),
  );

  final String id;
  final String fromUserId;
  final String toUserId;
  final String note;
  final String status;
  final DateTime? proposedTime;
  final DateTime? createdAt;
}

/// An in-app notification (`GET /v1/notifications`), already merged
/// server-side from Agora, Zulip and Mastodon where possible.
class AgoraNotification {
  const AgoraNotification({required this.id, required this.kind,
    this.title = '', this.body = '', this.data = const {},
    this.source = 'agora', this.read = false, this.createdAt});

  factory AgoraNotification.fromJson(Json j) => AgoraNotification(
    id: str(j['id']),
    kind: str(j['kind']),
    title: str(j['title']),
    body: str(j['body']),
    data: obj(j['data']),
    source: str(j['source'], 'agora'),
    read: boolean(j['read']),
    createdAt: date(j['created_at']),
  );

  final String id;
  final String kind;
  final String title;
  final String body;
  final Json data;

  /// agora / zulip / mastodon.
  final String source;
  final bool read;
  final DateTime? createdAt;
}

class NotificationPage {
  const NotificationPage({this.items = const [], this.unreadCount = 0, this.nextBefore});

  factory NotificationPage.fromJson(Json j) => NotificationPage(
    items: [for (final i in objList(j['items'])) AgoraNotification.fromJson(i)],
    unreadCount: integer(j['unread_count']),
    nextBefore: strOrNull(j['next_before']));

  final List<AgoraNotification> items;
  final int unreadCount;
  final String? nextBefore;
}

/// A study group (`/v1/groups`).
class AgoraGroup {
  const AgoraGroup({required this.id, required this.name, this.description = '',
    this.kind = 'study', this.aiPolicy = 'post', this.status = 'active',
    this.memberCount = 0, this.myRole, this.sizeNote, this.visibility = 'private', this.chatChannelId,
    this.maxMembers});

  factory AgoraGroup.fromJson(Json j) => AgoraGroup(
    id: str(j['id']),
    name: str(j['name']),
    description: str(j['description']),
    kind: str(j['kind'], 'study'),
    aiPolicy: str(j['ai_policy'], 'post'),
    status: str(j['status'], 'active'),
    memberCount: integer(j['member_count']),
    myRole: strOrNull(j['my_role']),
    sizeNote: strOrNull(j['size_note']),
    visibility: str(j['visibility'], 'private'),
    chatChannelId: strOrNull(j['chat_channel_id']),
    maxMembers: j['max_members'] == null ? null : integer(j['max_members']),
  );

  final String id;
  final String name;
  final String description;
  final String kind;
  final String aiPolicy;
  final String status;
  final int memberCount;
  final String? myRole;
  final String? sizeNote;

  /// `private` (invite only) or `public` (listed; people ask to join).
  final String visibility;

  /// The group's chat, as a conversation id; null while it is still being set up.
  final String? chatChannelId;

  /// How many people it takes; null from a server that does not say.
  final int? maxMembers;

  bool get isAdmin => myRole == 'admin' || myRole == 'owner';
  bool get isPublic => visibility == 'public';
}

/// Report reasons accepted by `POST /v1/moderation/reports`.
const reportReasons = ['spam', 'harassment', 'hate', 'sexual', 'violence',
  'self_harm', 'impersonation', 'scam', 'minor', 'other'];

/// YYYY-MM-DD for a birth date (date only, no time zone).
String birthDateString(DateTime d) =>
  '${d.year.toString().padLeft(4, '0')}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';

/// `POST /v1/chat/session`: the member's own chat account, so Chats opens with the Agora sign-in.
class ChatSession {
  const ChatSession({required this.realmUrl, required this.email, required this.userId, required this.apiKey});

  factory ChatSession.fromJson(Json j) => ChatSession(
    realmUrl: Uri.parse(str(j['realm_url'])), email: str(j['email']),
    userId: integer(j['user_id']), apiKey: str(j['api_key']));

  final Uri realmUrl;
  final String email;
  final int userId;
  final String apiKey;
}

/// A row of `GET /v1/chat/conversations`: a group's channel or a private chat.
class ChatConversation {
  const ChatConversation({required this.id, this.title = '', this.groupId, this.userIds = const []});

  factory ChatConversation.fromJson(Json j) => ChatConversation(id: str(j['conversation_id']),
    title: str(j['title']), groupId: strOrNull(j['group_id']), userIds: strList(j['user_ids']));

  /// The channel's number, or `dm:<every member's id in the chat app>`.
  final String id;

  /// The group's name, or the names of the other members.
  final String title;
  final String? groupId;

  /// The other members of a private chat, as Agora ids; accounts Agora does not know are left out.
  final List<String> userIds;

  bool get isDirect => id.startsWith('dm:');

  /// Ids in the chat app of everyone in a private chat, this member included.
  List<int> get memberIds => isDirect
    ? [for (final p in id.substring(3).split(',')) ?int.tryParse(p.trim())] : const [];
}
