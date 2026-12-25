import '../api/json_http.dart';

/// Paper Rooms and journal clubs, matched to `services/agora/modules/paperrooms/router.py` as read on 2026-12-25.

int? _year(Object? v) => v is num ? v.toInt() : null;

class RoomRow {
  const RoomRow({required this.id, required this.title, required this.authors, required this.year,
    required this.people, required this.network, required this.archived});

  factory RoomRow.fromJson(Json j) => RoomRow(id: str(j['id']), title: str(j['title'], 'A paper'),
    authors: strList(j['authors']), year: _year(j['year']), people: integer(j['people']),
    network: j['audience'] == 'network', archived: boolean(j['archived']));

  final String id, title;
  final List<String> authors;
  final int? year;
  final int people;
  final bool network, archived;
}

/// Someone else's room: who is behind the door, before going in.
class RoomDoor {
  const RoomDoor({required this.id, required this.title, required this.authors, required this.year,
    required this.hostId, required this.hostName, required this.people});

  factory RoomDoor.fromJson(Json j) => RoomDoor(id: str(j['id']), title: str(j['title'], 'A paper'),
    authors: strList(j['authors']), year: _year(j['year']), hostId: str(obj(j['host'])['user_id']),
    hostName: str(obj(j['host'])['display_name'], 'A member'), people: integer(j['people']));

  final String id, title, hostId, hostName;
  final List<String> authors;
  final int? year;
  final int people;
}

class Paper {
  const Paper({required this.title, required this.authors, required this.year, required this.url,
    this.abstract = '', this.details = ''});

  factory Paper.fromJson(Json j) => Paper(title: str(j['title'], 'Untitled'), authors: strList(j['authors']),
    year: _year(j['year']), url: str(j['url']), abstract: str(j['abstract']), details: str(j['details']));

  final String title, url, abstract;

  /// Where the details come from: `member` typed them in, `none` were found.
  final String details;
  final List<String> authors;
  final int? year;

  Map<String, Object?> toDetails() =>
    {'title': title, 'authors': authors, 'year': year, 'abstract': abstract, 'url': url};
}

typedef PaperLookup = ({Paper? paper, String? myRoomId, List<RoomDoor> openRooms});
typedef RoomMember = ({String userId, String name, bool isAgent, bool host, bool isMe, bool linkable});

class PaperRoom {
  const PaperRoom({required this.id, required this.groupId, required this.isHost, required this.archived,
    required this.network, required this.paper, required this.summary, required this.summaryState,
    required this.summaryHidden, required this.ownSummary, required this.ownBy, required this.ownIsMine,
    required this.questions, required this.questionsAreAi, required this.links, required this.members});

  factory PaperRoom.fromJson(Json j) {
    final own = j['member_summary'] is Map ? obj(j['member_summary']) : null;
    return PaperRoom(id: str(j['id']), groupId: str(j['group_id']), isHost: boolean(j['is_host']),
      archived: boolean(j['archived']), network: j['audience'] == 'network', paper: Paper.fromJson(obj(j['paper'])),
      summary: str(j['summary']), summaryState: str(j['summary_state']), summaryHidden: boolean(j['summary_hidden']),
      ownSummary: str(own?['text']), ownBy: str(own?['by']), ownIsMine: boolean(own?['mine']),
      questions: strList(j['questions']), questionsAreAi: boolean(j['questions_are_ai']),
      links: [for (final l in objList(j['links'])) (kind: str(l['kind']), url: str(l['url']))],
      members: [for (final m in objList(j['members'])) (userId: str(m['user_id']), name: str(m['display_name'], 'A member'),
        isAgent: boolean(m['is_agent']), host: boolean(m['host']), isMe: boolean(m['is_me']),
        linkable: boolean(m['linkable']))]);
  }

  final String id, groupId, summary, summaryState, ownSummary, ownBy;
  final bool isHost, archived, network, summaryHidden, ownIsMine, questionsAreAi;
  final Paper paper;
  final List<String> questions;
  final List<({String kind, String url})> links;
  final List<RoomMember> members;
}

const _cadence = {'weekly': 'Every week', 'biweekly': 'Every two weeks', 'monthly': 'Every month'};

class ClubRow {
  const ClubRow({required this.id, required this.name, required this.groupName, required this.cadence,
    required this.active, required this.nextAt, required this.nextTitle});

  factory ClubRow.fromJson(Json j) => ClubRow(id: str(j['id']), name: str(j['name']), groupName: str(j['group_name']),
    cadence: _cadence[j['cadence']] ?? 'Now and then', active: boolean(j['active']),
    nextAt: date(obj(j['next'])['start_at']), nextTitle: str(obj(j['next'])['title']));

  final String id, name, groupName, cadence, nextTitle;
  final bool active;
  final DateTime? nextAt;
}

class QueuedPaper {
  const QueuedPaper({required this.id, required this.paper, required this.votes, required this.voted,
    required this.by, required this.canRemove});

  factory QueuedPaper.fromJson(Json j) => QueuedPaper(id: str(j['id']), paper: Paper.fromJson(j),
    votes: integer(j['votes']), voted: boolean(j['voted']), by: str(j['by']), canRemove: boolean(j['can_remove']));

  final String id, by;
  final Paper paper;
  final int votes;
  final bool voted, canRemove;
}

class ClubMeeting {
  const ClubMeeting({required this.id, required this.startAt, required this.done, required this.paper,
    required this.fit, required this.people, required this.suitsMe});

  factory ClubMeeting.fromJson(Json j) => ClubMeeting(id: str(j['id']), startAt: date(j['start_at']),
    done: j['status'] == 'done', paper: j['paper'] is Map ? Paper.fromJson(obj(j['paper'])) : null,
    fit: integer(j['fit']), people: integer(j['people']), suitsMe: j['suits_me'] != false);

  final String id;
  final DateTime? startAt;
  final bool done, suitsMe;
  final Paper? paper;
  final int fit, people;
}

class PaperClub {
  const PaperClub({required this.id, required this.name, required this.groupId, required this.groupName,
    required this.cadence, required this.people, required this.isOrganiser, required this.active,
    required this.archived, required this.autoSchedule, required this.muted, required this.queue,
    required this.sessions});

  factory PaperClub.fromJson(Json j) => PaperClub(id: str(j['id']), name: str(j['name']), groupId: str(j['group_id']),
    groupName: str(j['group_name']), cadence: _cadence[j['cadence']] ?? 'Now and then', people: integer(j['people']),
    isOrganiser: boolean(j['is_organiser']), active: boolean(j['active']), archived: boolean(j['archived']),
    autoSchedule: boolean(j['auto_schedule']), muted: boolean(j['reminders_muted']),
    queue: [for (final p in objList(j['queue'])) QueuedPaper.fromJson(p)],
    sessions: [for (final s in objList(j['sessions'])) ClubMeeting.fromJson(s)]);

  final String id, name, groupId, groupName, cadence;
  final int people;
  final bool isOrganiser, active, archived, autoSchedule, muted;
  final List<QueuedPaper> queue;
  final List<ClubMeeting> sessions;

  bool get running => active && !archived;
}

typedef MeetingTime = ({DateTime at, int suits, int people, bool suitsMe});

class PaperRoomsApi {
  PaperRoomsApi(this.http);

  final JsonHttp http;
  static const _v = '/v1/paperrooms';

  String _r(String id) => '$_v/${Uri.encodeComponent(id)}';
  String _c(String id) => '$_v/clubs/${Uri.encodeComponent(id)}';

  Future<(List<RoomRow>, bool)> mine(int offset) async {
    final j = obj(await http.get(_v, query: {'offset': offset}));
    return ([for (final r in objList(j['rooms'])) RoomRow.fromJson(r)], boolean(j['more']));
  }

  /// Rooms connections opened to their network.
  Future<List<RoomDoor>> open() async =>
    [for (final d in objList(obj(await http.get('$_v/open'))['rooms'])) RoomDoor.fromJson(d)];

  Future<PaperLookup> lookup(String identifier) async {
    final j = obj(await http.get('$_v/lookup', query: {'identifier': identifier}));
    return (paper: j['paper'] is Map ? Paper.fromJson(obj(j['paper'])) : null, myRoomId: strOrNull(j['my_room_id']),
      openRooms: [for (final d in objList(j['open_rooms'])) RoomDoor.fromJson(d)]);
  }

  /// [details]: a paper nobody can look up, typed in.
  Future<PaperRoom> create({String? identifier, Paper? details, required bool network, required bool aiSummary}) async =>
    PaperRoom.fromJson(obj(await http.post(_v, body: {'identifier': ?identifier, 'details': ?details?.toDetails(),
      'audience': network ? 'network' : 'mine', 'ai_summary': aiSummary})));

  /// The room when the member is in it, else its door when a connection opened it (else 404: not open to them).
  Future<(PaperRoom?, RoomDoor?)> room(String id) async {
    try {
      return (PaperRoom.fromJson(obj(await http.get(_r(id)))), null);
    } on AgoraApiException catch (e) {
      if (e.statusCode != 404) rethrow;
      return (null, RoomDoor.fromJson(obj(await http.get('${_r(id)}/door'))));
    }
  }

  Future<void> join(String id) => http.post('${_r(id)}/join');

  Future<void> leave(String id) => http.post('${_r(id)}/leave');

  Future<void> setAudience(String id, {required bool network}) =>
    http.put('${_r(id)}/audience', body: {'audience': network ? 'network' : 'mine'});

  /// An empty text removes it.
  Future<void> writeSummary(String id, String text) => http.put('${_r(id)}/summary', body: {'text': text});

  Future<void> askAiSummary(String id) => http.post('${_r(id)}/regenerate');

  Future<void> hideSummary(String id, bool hidden) => http.put('${_r(id)}/summary/hidden', body: {'hidden': hidden});

  Future<(List<ClubRow>, bool)> clubs(int offset) async {
    final j = obj(await http.get('$_v/clubs', query: {'offset': offset}));
    return ([for (final c in objList(j['clubs'])) ClubRow.fromJson(c)], boolean(j['more']));
  }

  Future<PaperClub> club(String id) async => PaperClub.fromJson(obj(await http.get(_c(id))));

  Future<void> muteReminders(String id, bool muted) => http.put('${_c(id)}/reminders', body: {'muted': muted});

  Future<void> suggest(String clubId, {String? identifier, Paper? details}) => http.post('${_c(clubId)}/papers',
    body: {'identifier': ?identifier, 'details': ?details?.toDetails()});

  Future<void> removePaper(String paperId) => http.delete('$_v/clubs/papers/${Uri.encodeComponent(paperId)}');

  Future<void> vote(String paperId, bool on) => http.send(on ? 'POST' : 'DELETE',
    '$_v/clubs/papers/${Uri.encodeComponent(paperId)}/vote');

  Future<List<MeetingTime>> times(String clubId) async => [
    for (final t in objList(obj(await http.get('${_c(clubId)}/times'))['times']))
      if (date(t['start_at']) case final DateTime at)
        (at: at, suits: integer(t['suits']), people: integer(t['people']), suitsMe: t['suits_me'] != false)];

  Future<void> setMeeting(String clubId, DateTime at, {String? paperId}) => http.post('${_c(clubId)}/sessions',
    body: {'start_at': at.toUtc().toIso8601String(), 'paper_id': ?paperId});

  Future<void> moveMeeting(String id, DateTime at, {String? paperId}) =>
    http.patch('$_v/clubs/sessions/${Uri.encodeComponent(id)}',
      body: {'start_at': at.toUtc().toIso8601String(), 'paper_id': ?paperId});

  /// False: no time suits enough people.
  Future<bool> letAgoraPick(String clubId) async =>
    obj(await http.post('${_c(clubId)}/schedule'))['session_id'] != null;

  Future<void> cancelMeeting(String id) => http.post('$_v/clubs/sessions/${Uri.encodeComponent(id)}/cancel');

  /// Where the meeting's video call is.
  Future<String> videoCall(String sessionId) async =>
    str(obj(await http.get('/v1/meet/journalclub/${Uri.encodeComponent(sessionId)}'))['url']);
}
