import '../api/json_http.dart';

/// Missing Piece, matched to `services/agora/modules/missingpiece/router.py` as read on 2026-12-25.

/// One request: the author's own, one the member was asked about, or one on the open board.
class PieceRequest {
  const PieceRequest({required this.id, required this.authorId, required this.authorName, required this.title,
    required this.description, required this.skills, required this.field, required this.offers, required this.onBoard,
    required this.status, required this.createdAt, required this.mine, required this.groupId, required this.groupName,
    required this.helperName, required this.outcome, required this.note, required this.asked, required this.helping,
    required this.declined, required this.myStatus, required this.why, required this.myNote, required this.source,
    required this.referredBy});

  factory PieceRequest.fromJson(Json j) => PieceRequest(id: str(j['id']), authorId: str(j['author_id']),
    authorName: str(j['author_name'], 'A member'), title: str(j['title']), description: str(j['description']),
    skills: strList(j['skills']), field: str(j['field']), offers: strList(j['offers']),
    onBoard: j['visibility'] == 'board', status: str(j['status'], 'open'), createdAt: date(j['created_at']),
    mine: boolean(j['mine']), groupId: strOrNull(j['group_id']), groupName: strOrNull(j['group_name']),
    helperName: strOrNull(j['helper_name']), outcome: strOrNull(j['outcome']), note: str(j['resolution_note']),
    asked: integer(j['asked']), helping: integer(j['helping']), declined: integer(j['declined']),
    myStatus: strOrNull(j['my_status']), why: j['why'] is String ? str(j['why']) : '', myNote: str(j['my_note']),
    source: strOrNull(j['source']), referredBy: strOrNull(j['referred_by_name']));

  final String id, authorId, authorName, title, description, field, status, note, why, myNote;
  final List<String> skills, offers;
  final bool onBoard, mine;
  final DateTime? createdAt;
  final String? groupId, groupName, helperName, outcome, myStatus, source, referredBy;
  final int asked, helping, declined;

  bool get open => status == 'open';
}

/// Someone who offered to help.
class PieceHelper {
  const PieceHelper({required this.userId, required this.name, required this.note, required this.why,
    required this.source, required this.referredBy, required this.connection,
    this.replyId});

  factory PieceHelper.fromJson(Json j) => PieceHelper(userId: str(j['user_id']),
    name: str(j['display_name'], 'A member'), note: str(j['note']), why: j['why'] is String ? str(j['why']) : '',
    source: str(j['source']), referredBy: strOrNull(j['referred_by_name']), connection: str(j['connection'], 'none'),
    replyId: strOrNull(j['reply_id']));

  final String userId, name, note, why, source, connection;
  final String? referredBy, replyId;
}

class PingSettings {
  const PingSettings({required this.on, required this.weeklyLimit, required this.askedThisWeek, required this.paid});

  factory PingSettings.fromJson(Json j) => PingSettings(on: boolean(j['pings_enabled']),
    weeklyLimit: integer(j['weekly_limit']), askedThisWeek: integer(j['asked_this_week']),
    paid: boolean(j['paid_available']));

  final bool on, paid;
  final int weeklyLimit, askedThisWeek;
}

class TeamInvite {
  const TeamInvite({required this.id, required this.title, required this.kind, required this.deadline,
    required this.url, required this.inviterId, required this.inviterName, required this.createdAt});

  factory TeamInvite.fromJson(Json j) => TeamInvite(id: str(j['invite_id']), title: str(j['opportunity_title']),
    kind: strOrNull(j['opportunity_kind']), deadline: date(j['deadline']), url: str(j['url']),
    inviterId: str(j['inviter_id']), inviterName: str(j['inviter_name'], 'A member'), createdAt: date(j['created_at']));

  final String id, title, url, inviterId, inviterName;
  final String? kind;
  final DateTime? deadline, createdAt;
}

/// Someone looks for a team and the member's work fits. The person who asked does not know who was asked.
class TeamAsk {
  const TeamAsk({required this.id, required this.askerId, required this.askerName, required this.why, required this.yes,
    required this.createdAt, required this.title, required this.kind, required this.description, required this.deadline,
    required this.url});

  factory TeamAsk.fromJson(Json j) {
    final o = obj(j['opportunity']);
    return TeamAsk(id: str(j['ask_id']), askerId: str(j['asker_id']), askerName: str(j['asker_name'], 'A member'),
      why: str(j['why']), yes: j['status'] == 'interested', createdAt: date(j['created_at']), title: str(o['title']),
      kind: strOrNull(o['kind']), description: str(o['description']), deadline: date(o['deadline']), url: str(o['url']));
  }

  final String id, askerId, askerName, why, title, description, url;
  final String? kind;
  final bool yes;
  final DateTime? createdAt, deadline;
}

/// A call the member asked people about in private: a count, and only those who said they are interested.
class SentAsk {
  const SentAsk({required this.title, required this.asked, required this.interested});

  factory SentAsk.fromJson(Json j) => SentAsk(title: str(obj(j['opportunity'])['title']), asked: integer(j['asked']),
    interested: [for (final p in objList(j['interested'])) (userId: str(p['user_id']),
      name: str(p['display_name'], 'A member'), status: boolean(p['invited']) ? 'Invited' : 'Interested')]);

  final String title;
  final int asked;
  final List<TeamPerson> interested;
}

typedef TeamPerson = ({String userId, String name, String status});

class PieceTeam {
  const PieceTeam({required this.groupId, required this.name, required this.title, required this.createdAt,
    required this.people});

  factory PieceTeam.fromJson(Json j) => PieceTeam(groupId: str(j['group_id']), name: str(j['name'], 'Team'),
    title: str(j['opportunity_title']), createdAt: date(j['created_at']), people: [
      for (final p in objList(j['people'])) (userId: str(p['user_id']), name: str(p['display_name'], 'A member'),
        status: str(p['status']))]);

  final String groupId, name, title;
  final DateTime? createdAt;
  final List<TeamPerson> people;
}

class MissingPieceApi {
  MissingPieceApi(this.http);

  final JsonHttp http;
  static const _v = '/v1/missingpiece';
  static const page = 20;

  String _r(String id) => '$_v/requests/${Uri.encodeComponent(id)}';

  Future<(List<PieceRequest>, bool)> _page(String path, int offset) async {
    final rows = objList(await http.get('$_v/$path', query: {'limit': page, 'offset': offset}));
    return ([for (final r in rows) PieceRequest.fromJson(r)], rows.length >= page);
  }

  Future<(List<PieceRequest>, bool)> inbox(int offset) => _page('inbox', offset);

  Future<(List<PieceRequest>, bool)> mine(int offset) => _page('requests/mine', offset);

  Future<(List<PieceRequest>, bool)> board(int offset) => _page('board', offset);

  Future<PieceRequest> request(String id) async => PieceRequest.fromJson(obj(await http.get(_r(id))));

  Future<PieceRequest> post({required String title, required String description, required List<String> skills,
      required String field, required List<String> offers, required bool board, String? groupId}) async =>
    PieceRequest.fromJson(obj(await http.post('$_v/requests', body: {'title': title, 'description': description,
      'skills': skills, 'field': field, 'offers': offers, 'visibility': board ? 'board' : 'targeted',
      'group_id': groupId})));

  Future<void> help(String id, String note) =>
    http.post('${_r(id)}/respond', body: {'response': 'help', 'note': note});

  Future<void> decline(String id) => http.post('${_r(id)}/respond', body: {'response': 'decline', 'note': ''});

  Future<void> refer(String id, String userId) => http.post('${_r(id)}/refer', body: {'user_id': userId});

  Future<List<PieceHelper>> helpers(String id) async =>
    [for (final h in objList(await http.get('${_r(id)}/helpers'))) PieceHelper.fromJson(h)];

  /// The words a connect request to this helper starts with.
  Future<String> connectDraft(String id, String userId) async =>
    str(obj(await http.get('${_r(id)}/helpers/${Uri.encodeComponent(userId)}/connect'))['message']);

  Future<void> connect(String id, String userId, String note) =>
    http.post('${_r(id)}/helpers/${Uri.encodeComponent(userId)}/connect', body: {'note': note});

  Future<void> invite(String id, String userId, String groupId) =>
    http.post('${_r(id)}/helpers/${Uri.encodeComponent(userId)}/invite', body: {'group_id': groupId});

  Future<void> close(String id, {required String outcome, String? helperId, String note = ''}) =>
    http.post('${_r(id)}/close', body: {'helper_id': helperId, 'outcome': outcome, 'note': note});

  Future<PingSettings> settings() async => PingSettings.fromJson(obj(await http.get('$_v/settings')));

  Future<PingSettings> setPings(bool on) async =>
    PingSettings.fromJson(obj(await http.put('$_v/settings', body: {'pings_enabled': on})));

  Future<List<TeamInvite>> teamInvites() async =>
    [for (final i in objList(await http.get('$_v/team-invites'))) TeamInvite.fromJson(i)];

  Future<void> answerTeam(String inviteId, bool accept) =>
    http.post('$_v/team-invites/${Uri.encodeComponent(inviteId)}/answer', body: {'accept': accept});

  Future<List<TeamAsk>> teamAsks() async =>
    [for (final a in objList(await http.get('$_v/team-asks'))) TeamAsk.fromJson(a)];

  Future<void> answerAsk(String askId, bool interested) =>
    http.post('$_v/team-asks/${Uri.encodeComponent(askId)}/answer', body: {'interested': interested});

  Future<List<SentAsk>> asksSent() async =>
    [for (final a in objList(await http.get('$_v/team-asks/sent'))) SentAsk.fromJson(a)];

  Future<List<PieceTeam>> teams() async =>
    [for (final t in objList(await http.get('$_v/teams'))) PieceTeam.fromJson(t)];
}
