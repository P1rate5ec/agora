import '../api/json_http.dart';

/// Front Desk, matched to `services/agora/modules/frontdesk/router.py` as read on 2026-12-25. Notes, AI settings,
/// helpers and closing a desk are edited on the website.

class Desk {
  const Desk({required this.id, required this.title, required this.authors, required this.year, required this.status,
    required this.role, required this.waiting, required this.away, required this.awayMessage, required this.daily,
    required this.aiReady, required this.aiAnswers, required this.showsAi, required this.slug, required this.owner,
    required this.paper});

  factory Desk.fromJson(Json j) => Desk(id: str(j['id']), title: str(j['title'], 'A paper'),
    authors: j['authors'] is List ? strList(j['authors']) : [if (str(j['authors']).isNotEmpty) str(j['authors'])],
    year: j['year'] is num ? integer(j['year']) : null, status: str(j['status'], 'active'), role: str(j['role']),
    waiting: integer(j['waiting']), away: boolean(j['away']), awayMessage: str(j['away_message']),
    daily: j['digest'] == 'daily', aiReady: boolean(j['ai_ready']), aiAnswers: boolean(j['ai_answers']),
    showsAi: boolean(j['ai_answers_wanted']) || integer(j['approved_count']) > 0, slug: str(j['slug']),
    owner: str(obj(j['desk_owner'])['display_name'], 'An author'),
    paper: [for (final k in ['doi', 'arxiv_id', 'url', 'title']) if (str(j[k]).isNotEmpty) str(j[k])].firstOrNull ?? '');

  final String id, title, status, role, awayMessage, slug, owner;
  final List<String> authors;
  final int? year;
  final int waiting;
  final bool away, daily, aiReady, aiAnswers;

  /// AI answers were wanted or given here, so their list is worth showing.
  final bool showsAi;

  /// What names this paper when its author is checked again.
  final String paper;
}

typedef DeskSource = ({String ref, String title, bool quotable});

/// A reader's question as the desk's people see it (never who asked).
class DeskQuestion {
  const DeskQuestion({required this.id, required this.text, required this.status, required this.answer,
    required this.answeredBy, required this.draft, required this.reason, required this.sources, required this.askCount,
    required this.published, required this.byMember, required this.askerIgnored, required this.aiOk,
    required this.createdAt});

  factory DeskQuestion.fromJson(Json j) => DeskQuestion(id: str(j['id']), text: str(j['text']),
    status: str(j['status']), answer: str(j['answer']), answeredBy: str(j['answered_by']),
    draft: str(j['draft_answer']), reason: str(j['escalation_reason']), sources: [for (final s in objList(j['sources']))
      (ref: str(s['ref']), title: str(s['title']), quotable: boolean(s['quotable']))],
    askCount: integer(j['ask_count']), published: boolean(j['published']), byMember: boolean(j['asker_is_member']),
    askerIgnored: boolean(j['asker_ignored']), aiOk: boolean(j['ai_ok']), createdAt: date(j['created_at']));

  final String id, text, status, answer, answeredBy, draft, reason;
  final List<DeskSource> sources;
  final int askCount;
  final bool published, byMember, askerIgnored;

  /// The reader was told that an AI may see this question.
  final bool aiOk;
  final DateTime? createdAt;

  bool get waiting => status == 'escalated';
  bool get answered => status == 'resolved' || status == 'answered';
}

/// A question the member asked at somebody's desk.
class AskedQuestion {
  const AskedQuestion({required this.id, required this.question, required this.status, required this.answered,
    required this.answer, required this.answeredBy, required this.label, required this.message, required this.slug,
    required this.title, required this.askedAt});

  factory AskedQuestion.fromJson(Json j) => AskedQuestion(id: str(j['question_id']), question: str(j['question']),
    status: str(j['status']), answered: boolean(j['answered']), answer: str(j['answer']),
    answeredBy: str(j['answered_by']), label: str(j['label']), message: str(j['message']), slug: str(j['slug']),
    title: str(j['title'], 'A paper'), askedAt: date(j['asked_at']));

  final String id, question, status, answer, answeredBy, label, message, slug, title;
  final bool answered;
  final DateTime? askedAt;
}

class FrontDeskApi {
  FrontDeskApi(this.http);

  final JsonHttp http;
  static const _v = '/v1/frontdesk';
  static const page = 30;

  String _d(String id) => '$_v/desks/${Uri.encodeComponent(id)}';
  String _q(String desk, String q) => '${_d(desk)}/questions/${Uri.encodeComponent(q)}';

  Future<List<Desk>> mine() async => [for (final d in objList(await http.get('$_v/desks/mine'))) Desk.fromJson(d)];

  Future<Desk> desk(String id) async => Desk.fromJson(obj(await http.get(_d(id))));

  /// Opens a desk for a paper, or checks again whether the member is one of its authors.
  Future<Desk> open(String identifier) async =>
    Desk.fromJson(obj(await http.post('$_v/desks', body: {'identifier': identifier})));

  Future<void> change(String id, {bool? away, String? awayMessage, bool? daily}) => http.patch(_d(id), body: {
    'away': ?away, 'away_message': ?awayMessage, if (daily != null) 'digest': daily ? 'daily' : 'instant'});

  Future<void> accept(String id) => http.post('${_d(id)}/staff/accept');

  Future<void> leave(String id, String myUserId) => http.delete('${_d(id)}/staff/${Uri.encodeComponent(myUserId)}');

  /// How many notifications went out (0: nothing new).
  Future<int> sendSummary(String id) async => integer(obj(await http.post('${_d(id)}/digest/send'))['sent']);

  Future<(List<DeskQuestion>, bool)> questions(String id, String status, int offset) async {
    final rows = objList(await http.get('${_d(id)}/questions',
      query: {'status': status, 'limit': page, 'offset': offset}));
    return ([for (final q in rows) DeskQuestion.fromJson(q)], rows.length >= page);
  }

  Future<DeskQuestion> question(String desk, String id) async =>
    DeskQuestion.fromJson(obj(await http.get(_q(desk, id))));

  Future<void> answer(String desk, String id, String text, {bool publish = false, bool saveAsNote = false,
      bool quotable = false, bool replace = false, bool fromDraft = false}) => http.post('${_q(desk, id)}/answer', body: {'text': text,
        'publish': publish, 'save_as_note': saveAsNote, 'quotable': saveAsNote && quotable, 'replace': replace,
        'from_draft': fromDraft});

  /// Whether the new draft repeats words from a private note (only this answer says so).
  Future<bool> draft(String desk, String id) async =>
    boolean(obj(await http.post('${_q(desk, id)}/draft'))['repeats_private_note']);

  Future<void> approve(String desk, String id) => http.post('${_q(desk, id)}/approve', body: {'publish': false});

  Future<void> publish(String desk, String id, bool on) =>
    http.post('${_q(desk, id)}/publish', body: {'published': on});

  Future<void> dismiss(String desk, String id) => http.post('${_q(desk, id)}/dismiss');

  Future<void> ignoreAsker(String desk, String id, bool ignore) =>
    http.post('${_q(desk, id)}/ignore-asker', body: {'ignore': ignore});

  Future<void> saveNote(String desk, String id, {required bool quotable}) =>
    http.post('${_q(desk, id)}/save-note', query: {'quotable': quotable});

  Future<void> report(String desk, String id, String reason, String details) =>
    http.post('${_q(desk, id)}/report', body: {'reason': reason, 'details': details});

  Future<(List<AskedQuestion>, bool)> asked(int offset) async {
    final j = obj(await http.get('$_v/asked', query: {'offset': offset}));
    return ([for (final q in objList(j['items'])) AskedQuestion.fromJson(q)], boolean(j['more']));
  }

  Future<void> takeBack(AskedQuestion q) => http.post(
    '$_v/public/${Uri.encodeComponent(q.slug)}/questions/${Uri.encodeComponent(q.id)}/withdraw',
    body: {'asker_token': ''});
}
