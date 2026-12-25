/// Launch-core routes the phone lacked until 2026-12-19: search, safety
/// lists (blocked people, muted words, own reports, actions and appeals),
/// sign-in sessions, support tickets and public group discovery.
///
/// Shapes read from `services/agora/modules/{search,moderation,security,
/// support,groups}/` routers on 2026-12-19. Readers are tolerant: a missing
/// field gives an empty value, never a crash.
library;

import 'json_http.dart';

/// One search hit (`search/service.py result`).
class SearchHit {
  const SearchHit({required this.type, required this.id, required this.title, this.snippet = ''});

  factory SearchHit.fromJson(Json j) => SearchHit(type: str(j['type']), id: str(j['id']),
    title: str(j['title']), snippet: str(j['snippet']));

  /// `people`, `groups`, `posts`, `questions`, `papers` or `messages`.
  final String type;
  final String id;
  final String title;
  final String snippet;
}

class BlockedPerson {
  const BlockedPerson({required this.userId, this.displayName = 'Member'});

  factory BlockedPerson.fromJson(Json j) =>
    BlockedPerson(userId: str(j['blocked_id']), displayName: str(j['display_name'], 'Member'));

  final String userId;
  final String displayName;
}

class MutedWord {
  const MutedWord({required this.id, required this.phrase, this.expiresAt});

  factory MutedWord.fromJson(Json j) =>
    MutedWord(id: str(j['id']), phrase: str(j['phrase']), expiresAt: date(j['expires_at']));

  final String id;
  final String phrase;

  /// Null: muted until removed.
  final DateTime? expiresAt;
}

/// A report this member filed: status and outcome category only.
class MyReport {
  const MyReport({required this.id, this.kind = '', this.reason = '', this.status = '', this.outcome, this.createdAt});

  factory MyReport.fromJson(Json j) => MyReport(id: str(j['id']), kind: str(j['kind']), reason: str(j['reason']),
    status: str(j['status']), outcome: strOrNull(j['outcome']), createdAt: date(j['created_at']));

  final String id;
  final String kind;
  final String reason;
  final String status;
  final String? outcome;
  final DateTime? createdAt;
}

/// A moderation action taken on this member's account or content.
class ActionOnMe {
  const ActionOnMe({required this.id, this.kind = '', this.reason = '', this.reasonCategory = 'other',
    this.active = false, this.createdAt, this.appealStatus, this.appealNote});

  factory ActionOnMe.fromJson(Json j) {
    final appeal = j['appeal'] is Map ? obj(j['appeal']) : null;
    return ActionOnMe(id: str(j['id']), kind: str(j['kind']), reason: str(j['reason']),
      reasonCategory: str(j['reason_category'], 'other'), active: boolean(j['active']),
      createdAt: date(j['created_at']),
      appealStatus: appeal == null ? null : str(appeal['status']),
      appealNote: appeal == null ? null : strOrNull(appeal['decision_note']));
  }

  final String id;
  final String kind;
  final String reason;
  final String reasonCategory;
  final bool active;
  final DateTime? createdAt;

  /// Null: not appealed yet (one appeal per action).
  final String? appealStatus;
  final String? appealNote;
}

/// A signed-in session (`security/service.py list_sessions`). Never an IP address.
class SignInSession {
  const SignInSession({required this.id, this.device = '', this.startedAt, this.lastActiveAt, this.current = false});

  factory SignInSession.fromJson(Json j) => SignInSession(id: str(j['id']), device: str(j['device']),
    startedAt: date(j['started_at']), lastActiveAt: date(j['last_active_at']), current: boolean(j['current']));

  final String id;
  final String device;
  final DateTime? startedAt;
  final DateTime? lastActiveAt;
  final bool current;
}

class TicketMessage {
  const TicketMessage({this.fromStaff = false, this.body = '', this.createdAt});

  factory TicketMessage.fromJson(Json j) =>
    TicketMessage(fromStaff: boolean(j['from_staff']), body: str(j['body']), createdAt: date(j['created_at']));

  final bool fromStaff;
  final String body;
  final DateTime? createdAt;
}

/// A support ticket (`support/service.py to_dict`).
class SupportTicket {
  const SupportTicket({required this.id, this.category = '', this.subject = '', this.status = 'open',
    this.lastActivityAt, this.messages = const []});

  factory SupportTicket.fromJson(Json j) => SupportTicket(id: str(j['id']), category: str(j['category']),
    subject: str(j['subject']), status: str(j['status'], 'open'), lastActivityAt: date(j['last_activity_at']),
    messages: [for (final m in objList(j['messages'])) TicketMessage.fromJson(m)]);

  final String id;
  final String category;
  final String subject;

  /// `open` (with Agora), `waiting` (Agora replied) or `closed`.
  final String status;
  final DateTime? lastActivityAt;
  final List<TicketMessage> messages;
}

/// A public group's card (`groups/discovery.py card`).
class GroupCard {
  const GroupCard({required this.id, required this.name, this.description = '', this.memberCount = 0,
    this.state = 'none'});

  factory GroupCard.fromJson(Json j) => GroupCard(id: str(j['id']), name: str(j['name']),
    description: str(j['description']), memberCount: integer(j['member_count']),
    state: str(j['state'] ?? j['my_state'], 'none'));

  final String id;
  final String name;
  final String description;
  final int memberCount;

  /// This member's standing: `none`, `member`, `requested`, `invited`...
  final String state;
}

class CareClient {
  CareClient(this.http);

  final JsonHttp http;
  static const _v = '/v1';

  /// Categories a signed-in member may pick (`support/service.py CATEGORIES`).
  static const ticketCategories = {
    'account': 'My account',
    'security': 'Sign-in and security',
    'safety': 'Safety',
    'bug': 'Something is broken',
    'feature': 'An idea for Agora',
    'privacy': 'Privacy and my data',
    'other': 'Something else',
  };

  // ---- search -----------------------------------------------------------

  /// `GET /v1/search`. The server refuses very short queries with an empty list.
  Future<List<SearchHit>> search(String q, {String type = 'all', int limit = 20}) async => [
    for (final r in objList(obj(await http.get('$_v/search', query: {'q': q, 'type': type, 'limit': limit}))['results']))
      SearchHit.fromJson(r)];

  // ---- safety -----------------------------------------------------------

  Future<List<BlockedPerson>> blocked() async =>
    [for (final b in objList(await http.get('$_v/moderation/blocks'))) BlockedPerson.fromJson(b)];

  Future<void> unblock(String userId) => http.delete('$_v/moderation/blocks/$userId');

  Future<List<MutedWord>> mutedWords() async =>
    [for (final w in objList(await http.get('$_v/moderation/muted-words'))) MutedWord.fromJson(w)];

  /// [duration]: `1d`, `7d`, `30d` or `forever`.
  Future<MutedWord> muteWord(String phrase, {String duration = 'forever'}) async =>
    MutedWord.fromJson(obj(await http.post('$_v/moderation/muted-words', body: {'phrase': phrase, 'duration': duration})));

  Future<void> unmuteWord(String id) => http.delete('$_v/moderation/muted-words/$id');

  Future<List<MyReport>> myReports() async =>
    [for (final r in objList(await http.get('$_v/moderation/reports/mine'))) MyReport.fromJson(r)];

  Future<List<ActionOnMe>> actionsOnMe() async =>
    [for (final a in objList(await http.get('$_v/moderation/me/actions'))) ActionOnMe.fromJson(a)];

  Future<void> appeal(String actionId, String text) =>
    http.post('$_v/moderation/actions/$actionId/appeal', body: {'text': text});

  // ---- sign-in sessions -------------------------------------------------

  Future<List<SignInSession>> sessions() async =>
    [for (final s in objList(obj(await http.get('$_v/security/sessions'))['items'])) SignInSession.fromJson(s)];

  Future<void> endSession(String id) => http.delete('$_v/security/sessions/$id');

  // ---- support ----------------------------------------------------------

  Future<List<SupportTicket>> tickets() async {
    final raw = await http.get('$_v/support/tickets');
    final list = raw is List ? raw : obj(raw)['items'] ?? obj(raw)['tickets'];
    return [for (final t in objList(list)) SupportTicket.fromJson(t)];
  }

  Future<SupportTicket> ticket(String id) async =>
    SupportTicket.fromJson(obj(await http.get('$_v/support/tickets/$id')));

  Future<SupportTicket> openTicket({required String category, required String subject, required String body}) async =>
    SupportTicket.fromJson(obj(await http.post('$_v/support/tickets',
      body: {'category': category, 'subject': subject, 'body': body})));

  /// Signed out: only for getting into an account; the answer comes by e-mail.
  Future<void> contactSignedOut({required String email, required String subject, required String body}) =>
    http.post('$_v/support/contact',
      body: {'email': email, 'subject': subject, 'body': body, 'category': 'account'});

  /// "How is Agora for you?": 1 (very poor) to 5 (very good), and a few words.
  Future<void> sendFeedback(int rating, String text) =>
    http.post('$_v/support/feedback', body: {'rating': rating, 'text': text});

  Future<void> replyToTicket(String id, String body) => http.post('$_v/support/tickets/$id/reply', body: {'body': body});

  Future<void> closeTicket(String id) => http.post('$_v/support/tickets/$id/close');

  // ---- public groups ----------------------------------------------------

  /// `GET /v1/groups/explore`: public groups only (private ones are reached by invite).
  Future<List<GroupCard>> exploreGroups({String q = '', int limit = 20}) async => [
    for (final g in objList(obj(await http.get('$_v/groups/explore', query: {'q': q, 'limit': limit}))['groups']))
      GroupCard.fromJson(g)];

  /// Asks the group's admins to let this member in.
  Future<void> requestToJoin(String groupId, {String note = ''}) =>
    http.post('$_v/groups/$groupId/join-requests', body: {'note': note});
}
