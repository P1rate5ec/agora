/// Typed models for MVP screens added in wave 2 (requests interviews,
/// groups, assistant, moderation policy, settings), matched to
/// `services/agora/modules/{requests,groups,bots,agents,moderation,notifications}/router.py`
/// as read on 2026-12-05.
library;

import 'json_http.dart';

/// `_iv()` in requests/router.py: the interview opened on accept.
class Interview {
  const Interview({required this.id, this.kind = 'pair', this.conversationId,
    this.jitsiUrl, this.rateDueAt, this.groupId, this.status = '', this.otherUserId,
    this.otherDisplayName, this.myRatingDone = false});

  factory Interview.fromJson(Json j) => Interview(
    id: str(j['id']), kind: str(j['kind'], 'pair'),
    conversationId: strOrNull(j['conversation_id']), jitsiUrl: strOrNull(j['jitsi_url']),
    rateDueAt: date(j['rate_due_at']), groupId: strOrNull(j['group_id']),
    status: str(j['status']), otherUserId: strOrNull(j['other_user_id']),
    otherDisplayName: strOrNull(j['other_display_name']), myRatingDone: boolean(j['my_rating_done']));

  final String id;
  final String kind;

  /// The other person of a pair interview (`GET /requests/interviews`).
  final String? otherUserId;
  final String? otherDisplayName;

  /// This member's own rating is in. The other side's rating is never sent.
  final bool myRatingDone;

  /// Zulip conversation (DM) id opened by the bridge bot.
  final String? conversationId;
  final String? jitsiUrl;
  final DateTime? rateDueAt;
  final String? groupId;
  final String status;
}

/// `POST /v1/requests/{id}/accept` -> `{request, interview}`.
class AcceptResult {
  const AcceptResult({required this.requestId, required this.interview});

  factory AcceptResult.fromJson(Json j) => AcceptResult(
    requestId: str(obj(j['request'])['id']),
    interview: Interview.fromJson(obj(j['interview'])));

  final String requestId;
  final Interview interview;
}

/// `GET /v1/groups/{id}/members` row.
class GroupMember {
  const GroupMember({required this.userId, this.displayName = '', this.role = 'member',
    this.isAgent = false});

  factory GroupMember.fromJson(Json j) => GroupMember(
    userId: str(j['user_id']), displayName: str(j['display_name']),
    role: str(j['role'], 'member'), isAgent: boolean(j['is_agent']));

  final String userId;
  final String displayName;
  final String role;
  final bool isAgent;
}

/// Group AI policies (groups/service.py AI_POLICIES).
const groupAiPolicies = {
  'humans_only': 'Humans only (no AI agents)',
  'read': 'AI may read, not post',
  'post': 'AI may read and post',
};

/// `GET /v1/bots/groups/{group_id}` row (bots/service.py public_view + config).
class GroupBot {
  const GroupBot({required this.id, required this.name, this.handle = '',
    this.description = '', this.kind = '', this.label = '', this.commands = const []});

  factory GroupBot.fromJson(Json j) => GroupBot(
    id: str(j['id']), name: str(j['name']), handle: str(j['handle']),
    description: str(j['description']), kind: str(j['kind']), label: str(j['label']),
    commands: [for (final c in (j['commands'] is List ? j['commands'] as List : const []))
      c is Map ? str(c['name'] ?? c['command']) : '$c']);

  final String id;
  final String name;
  final String handle;
  final String description;
  final String kind;

  /// Server-provided label, e.g. "Third-party bot (not run by Agora)".
  final String label;
  final List<String> commands;
}

/// `POST /v1/agents/groups/{id}/ask` -> `{answer, label, delivered}`.
class AssistantAnswer {
  const AssistantAnswer({required this.answer, this.label = 'AI', this.delivered = 'response'});

  factory AssistantAnswer.fromJson(Json j) => AssistantAnswer(
    answer: str(j['answer']), label: str(j['label'], 'AI'),
    delivered: str(j['delivered'], 'response'));

  final String answer;

  /// Always shown next to the answer: AI output is labelled.
  final String label;
  final String delivered;
}

/// `GET /v1/moderation/policy` (no auth needed).
class ModerationPolicy {
  const ModerationPolicy({this.minimumAge = 18, this.summary = const [],
    this.contactEmail = '', this.reportResponse = ''});

  factory ModerationPolicy.fromJson(Json j) => ModerationPolicy(
    minimumAge: j['minimum_age'] == null ? 18 : integer(j['minimum_age']),
    summary: strList(j['summary']), contactEmail: str(j['contact_email']),
    reportResponse: str(j['report_response']));

  final int minimumAge;
  final List<String> summary;
  final String contactEmail;
  final String reportResponse;
}

/// Report reasons accepted by moderation/router.py ReportIn.
const reportReasonLabels = {
  'spam': 'Spam', 'harassment': 'Harassment', 'hate': 'Hate', 'sexual': 'Sexual content',
  'violence': 'Violence', 'self_harm': 'Self-harm', 'impersonation': 'Impersonation',
  'scam': 'Scam', 'minor': 'Involves a minor', 'other': 'Other',
};

/// Report target kinds accepted by ReportIn.
const reportKinds = {'user', 'chat_message', 'feed_status', 'profile', 'group', 'agent', 'question', 'question_post', 'content', 'other'};

/// `GET|PUT /v1/agents/settings` (the parts the phone edits).
class AgentSettings {
  const AgentSettings({this.aiOptIn = false, this.allowPrescreen = false, this.allowRooms = false});

  factory AgentSettings.fromJson(Json j) => AgentSettings(
    aiOptIn: boolean(j['ai_opt_in']), allowPrescreen: boolean(j['allow_prescreen']),
    allowRooms: boolean(j['allow_rooms']));

  final bool aiOptIn;
  final bool allowPrescreen;
  final bool allowRooms;
}

/// What reaches the member for one kind, by channel: `in_app`, `push`, `email` (at once), `email_digest`. Only the
/// channels somebody chose are in it.
typedef KindFlags = Map<String, bool>;

/// `GET|PUT /v1/notifications/preferences`.
class NotificationPrefs {
  const NotificationPrefs({this.kinds = const {}, this.defaults = const {}, this.emailKinds = const {},
    this.emailOptOut = false, this.language, this.asksLanguage = false, this.quietStart, this.quietEnd,
    this.timezone, this.pushIncludeBody = false});

  factory NotificationPrefs.fromJson(Json j) => NotificationPrefs(
    kinds: {for (final e in obj(j['kinds']).entries) e.key: _flags(e.value)},
    defaults: _flags(j['defaults']), emailKinds: strList(j['email_kinds']).toSet(),
    emailOptOut: boolean(j['email_opt_out']), language: strOrNull(j['language']), asksLanguage: j.containsKey('language'),
    quietStart: strOrNull(j['quiet_start']), quietEnd: strOrNull(j['quiet_end']),
    timezone: strOrNull(j['timezone']), pushIncludeBody: boolean(j['push_include_body']));

  static KindFlags _flags(Object? v) => {for (final e in obj(v).entries) if (e.value is bool) e.key: e.value! as bool};

  /// What the server uses for a channel nobody chose about, when it does not say itself.
  static const _defaults = {'in_app': true, 'push': true};

  final Map<String, KindFlags> kinds;
  final KindFlags defaults;

  /// Kinds Agora can e-mail at once; empty from a server that has only the digest.
  final Set<String> emailKinds;
  final bool emailOptOut;

  /// Language of the e-mail Agora sends: `en`, `fr` or null (never chosen: both).
  final String? language;

  /// The server has the choice of language.
  final bool asksLanguage;
  final String? quietStart;
  final String? quietEnd;
  final String? timezone;
  final bool pushIncludeBody;

  /// Is [channel] on for [kind]? The same rule as the server's (notifications/service.py `flags_for`): the most
  /// specific choice wins, channel by channel: `chat.message`, then `chat`, then `*`, then the default.
  bool isOn(String kind, String channel) {
    final parts = kind.split('.');
    for (final k in [if (kind != '*') for (var n = parts.length; n > 0; n--) parts.take(n).join('.'), '*']) {
      if (kinds[k]?[channel] case final bool v) return v;
    }
    return defaults[channel] ?? _defaults[channel] ?? false;
  }

  /// The channels there are for [kind], in the order shown.
  List<String> channelsOf(String kind) =>
    ['in_app', 'push', if (emailKinds.contains(kind)) 'email', 'email_digest'];
}

/// Profile fields with per-field visibility (profile/service.py CONTENT_FIELDS).
const profileContentFields = [
  'display_name', 'bio', 'fields', 'methods', 'topics', 'career_stage', 'goals',
  'languages', 'timezone', 'open_questions', 'availability', 'links',
];

/// Visibility levels (profile/schemas.py Level).
const visibilityLevels = ['public', 'followers', 'matches', 'private'];
