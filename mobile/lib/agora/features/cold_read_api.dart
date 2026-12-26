import '../api/json_http.dart';

/// Cold Read, matched to `services/agora/modules/coldread/router.py` as read on 2026-12-25.

/// The four questions, with the words used when the server sends none.
const coldReadQuestions = {'about': 'What is this about?', 'found': 'What did they find?',
  'matters': 'Why does it matter?', 'confused': 'What confused you?'};

class ColdReadMe {
  const ColdReadMe({required this.volunteer, required this.readsGiven, required this.helpfulReads,
    required this.readersNext, required this.readsLeftToday, required this.aiReady, required this.aiOptedIn});

  factory ColdReadMe.fromJson(Json j) => ColdReadMe(volunteer: boolean(j['volunteer']),
    readsGiven: integer(j['reads_given']), helpfulReads: integer(j['helpful_reads']),
    readersNext: integer(j['readers_next']),
    readsLeftToday: j['reads_left_today'] is num ? integer(j['reads_left_today']) : null,
    aiReady: boolean(j['ai_ready']), aiOptedIn: boolean(j['ai_opted_in']));

  final bool volunteer, aiReady, aiOptedIn;
  final int readsGiven, helpfulReads, readersNext;
  final int? readsLeftToday;
}

class ReadInvitation {
  const ReadInvitation({required this.id, required this.opened, required this.expiresAt, required this.secondsLeft,
    required this.answerDeadline});

  factory ReadInvitation.fromJson(Json j) => ReadInvitation(id: str(j['assignment_id']), opened: j['status'] == 'opened',
    expiresAt: date(j['expires_at']), secondsLeft: integer(j['seconds_left']), answerDeadline: date(j['answer_deadline']));

  final String id;
  final bool opened;
  final DateTime? expiresAt, answerDeadline;
  final int secondsLeft;
}

/// An opened read. [text] is empty once the server's minute is over.
class ColdReadOpen {
  const ColdReadOpen({required this.id, required this.title, required this.text, required this.notice,
    required this.window, required this.secondsLeft, required this.answerDeadline, required this.questions});

  factory ColdReadOpen.fromJson(Json j) => ColdReadOpen(id: str(j['assignment_id']), title: str(j['title']),
    text: str(j['text']), notice: str(j['notice']), window: j['window_seconds'] is num ? integer(j['window_seconds']) : 60,
    secondsLeft: integer(j['seconds_left']), answerDeadline: date(j['answer_deadline']),
    questions: {for (final q in coldReadQuestions.entries) q.key: str(obj(j['questions'])[q.key], q.value)});

  final String id, title, text, notice;
  final int window, secondsLeft;
  final DateTime? answerDeadline;
  final Map<String, String> questions;
}

class SubmissionRow {
  const SubmissionRow({required this.id, required this.title, required this.open, required this.readings,
    required this.createdAt});

  factory SubmissionRow.fromJson(Json j) => SubmissionRow(id: str(j['id']), title: str(j['title']),
    open: j['status'] == 'open', readings: integer(j['readings']), createdAt: date(j['created_at']));

  final String id, title;
  final bool open;
  final int readings;
  final DateTime? createdAt;
}

/// What one reader understood. The author never learns who wrote it.
class Reading {
  const Reading({required this.id, required this.label, required this.ai, required this.understood,
    required this.helpful, required this.canThank, required this.missed});

  factory Reading.fromJson(Json j) => Reading(id: str(j['id']), label: str(j['label'], 'A reader'), ai: boolean(j['ai']),
    understood: {for (final k in coldReadQuestions.keys) k: str(obj(j['understood'])[k])},
    helpful: j['helpful'] is bool ? j['helpful'] as bool : null, canThank: boolean(j['can_thank_by_name']),
    missed: strList(j['terms_missed']));

  final String id, label;
  final bool ai, canThank;
  final bool? helpful;
  final Map<String, String> understood;
  final List<String> missed;
}

class Submission {
  const Submission({required this.id, required this.title, required this.open, required this.wanted,
    required this.pending, required this.openUntil, required this.abstract, required this.readings,
    required this.missedByAll, required this.comparison, required this.comparisonByAi, required this.sealed,
    required this.openedBy, required this.maxOpens});

  factory Submission.fromJson(Json j) => Submission(id: str(j['id']), title: str(j['title']), open: j['status'] == 'open',
    wanted: integer(j['readers_wanted']), pending: integer(j['pending_readers']), openUntil: date(j['open_until']),
    abstract: str(j['abstract']), readings: [for (final r in objList(j['readings'])) Reading.fromJson(r)],
    missedByAll: strList(j['terms_missed_by_all']), comparison: str(j['comparison']),
    comparisonByAi: j['comparison_by'] == 'llm', sealed: j['seal_id'] != null,
    openedBy: integer(j['opened_by']), maxOpens: integer(j['max_opens']));

  final String id, title, abstract, comparison;
  final bool open, comparisonByAi, sealed;
  final int wanted, pending;

  /// People who saw the text so far, and the most who ever can.
  final int openedBy, maxOpens;
  final DateTime? openUntil;
  final List<Reading> readings;
  final List<String> missedByAll;
}

class ColdReadApi {
  ColdReadApi(this.http);

  final JsonHttp http;
  static const _v = '/v1/coldread';

  String _read(String id) => '$_v/reads/${Uri.encodeComponent(id)}';
  String _sub(String id) => '$_v/submissions/${Uri.encodeComponent(id)}';
  String _reading(String id) => '$_v/readings/${Uri.encodeComponent(id)}';

  Future<ColdReadMe> me() async => ColdReadMe.fromJson(obj(await http.get('$_v/me')));

  Future<void> volunteer(bool active) => http.post('$_v/volunteer', body: {'active': active});

  Future<List<ReadInvitation>> invitations() async =>
    [for (final i in objList(await http.get('$_v/invitations'))) ReadInvitation.fromJson(i)];

  /// Starts the minute. Only once: after that [resume].
  Future<ColdReadOpen> open(String id) async =>
    ColdReadOpen.fromJson(obj(await http.post('${_read(id)}/open', body: {'ack_confidentiality': true})));

  Future<ColdReadOpen> resume(String id) async => ColdReadOpen.fromJson(obj(await http.get(_read(id))));

  /// [answers]: about, found, matters, confused.
  Future<void> answer(String id, Map<String, String> answers, {required bool thanksOk}) =>
    http.post('${_read(id)}/answer', body: {...answers, 'thanks_ok': thanksOk});

  Future<void> decline(String id, {bool neverAgain = false}) =>
    http.post('${_read(id)}/decline', body: {'never_again': neverAgain});

  Future<void> report(String id, String reason, String details) =>
    http.post('${_read(id)}/report', body: {'reason': reason, 'details': details});

  /// [target] is `outside_field`, `anyone` or `field` (then [field] names it).
  Future<Submission> submit({required String title, required String abstract, required String target,
      String field = ''}) async => Submission.fromJson(obj(await http.post('$_v/submissions',
        body: {'title': title, 'abstract': abstract, 'target': target, 'target_field': field})));

  Future<(List<SubmissionRow>, bool)> submissions(int offset) async {
    final j = obj(await http.get('$_v/submissions', query: {'offset': offset}));
    return ([for (final s in objList(j['items'])) SubmissionRow.fromJson(s)], boolean(j['more']));
  }

  Future<Submission> submission(String id) async => Submission.fromJson(obj(await http.get(_sub(id))));

  Future<void> close(String id) => http.post('${_sub(id)}/close');

  Future<void> compare(String id) => http.post('${_sub(id)}/compare');

  Future<void> askAiReader(String id) => http.post('${_sub(id)}/ai-reader');

  Future<void> remove(String id) => http.delete(_sub(id));

  Future<void> helpful(String readingId, bool yes, {String note = ''}) =>
    http.post('${_reading(readingId)}/helpful', body: {'helpful': yes, 'note': note});

  Future<void> reportReading(String readingId, String reason, String details) =>
    http.post('${_reading(readingId)}/report', body: {'reason': reason, 'details': details});
}
