import '../api/json_http.dart';

/// Second Opinion, matched to `services/agora/modules/secondopinion/router.py` as read on 2026-12-25. The free ladder
/// only: no price is ever sent from the phone.

class OpinionAnswer {
  const OpinionAnswer({required this.text, required this.confidence, required this.references, required this.step,
    required this.userId, required this.name, required this.verified, required this.relevantWorks});

  factory OpinionAnswer.fromJson(Json j) {
    final r = obj(j['responder']);
    return OpinionAnswer(text: strOrNull(j['text']) ?? str(j['withheld']),
      confidence: j['confidence'] is num ? (j['confidence'] as num).toDouble() : null,
      references: strList(j['references']), step: str(j['step']), userId: str(r['user_id']),
      name: str(r['display_name'], 'A member'), verified: boolean(r['verified']),
      relevantWorks: integer(obj(r['evidence'])['relevant_works']));
  }

  final String text, step, userId, name;
  final double? confidence;
  final List<String> references;
  final bool verified;
  final int relevantWorks;
}

/// A question as this member may see it: only a teaser until a confidential one is taken.
class Opinion {
  const Opinion({required this.id, required this.role, required this.state, required this.question,
    required this.confidential, required this.mustAgree, required this.step, required this.claimedStep,
    required this.stepDeadline, required this.reviewUntil, required this.autoAccepted, required this.endedWhy,
    required this.createdAt, required this.actions, required this.answer, this.closedNote});

  factory Opinion.fromJson(Json j) => Opinion(id: str(j['id']), role: str(j['role']), state: str(j['state']),
    question: strOrNull(j['question']) ?? strOrNull(j['teaser'])
      ?? (str(j['state']) == 'cancelled' ? 'A question that was cancelled' : 'A question you were asked'),
    closedNote: strOrNull(j['closed_note']), confidential: boolean(j['confidential']),
    mustAgree: boolean(j['requires_confidentiality']), step: str(j['step']), claimedStep: strOrNull(j['claimed_step']),
    stepDeadline: date(j['step_deadline']), reviewUntil: date(j['review_until']),
    autoAccepted: j['accepted_by'] == 'auto', endedWhy: strOrNull(j['ended_why']), createdAt: date(j['created_at']),
    actions: strList(j['actions']).toSet(), answer: j['answer'] is Map ? OpinionAnswer.fromJson(obj(j['answer'])) : null);

  final String id, role, state, question, step;
  final bool confidential, mustAgree, autoAccepted;
  final String? claimedStep, endedWhy, closedNote;
  final DateTime? stepDeadline, reviewUntil, createdAt;

  /// What the server accepts from this member now; nothing else is offered.
  final Set<String> actions;
  final OpinionAnswer? answer;

  bool can(String action) => actions.contains(action);
}

class ExpertProfile {
  const ExpertProfile({required this.fields, required this.available, required this.note, required this.institution,
    required this.confidential, required this.weeklyCap, required this.verified, required this.papers,
    required this.takenThisWeek, required this.answers, required this.acceptanceRate});

  factory ExpertProfile.fromJson(Json j) => ExpertProfile(fields: strList(j['fields']),
    available: boolean(j['available']), note: str(j['availability_note']), institution: str(j['institution']),
    confidential: boolean(j['accepts_confidential']), weeklyCap: integer(j['weekly_cap']),
    verified: boolean(j['verified']), takenThisWeek: integer(j['taken_this_week']),
    papers: {for (final e in obj(obj(j['evidence'])['fields']).entries) e.key: integer(obj(e.value)['n'])},
    answers: integer(obj(j['quality'])['answers']),
    acceptanceRate: obj(j['quality'])['acceptance_rate'] is num
      ? (obj(j['quality'])['acceptance_rate']! as num).toDouble() : null);

  final List<String> fields;
  final bool available, confidential, verified;
  final String note, institution;
  final int weeklyCap, takenThisWeek, answers;
  final Map<String, int> papers;
  final double? acceptanceRate;
}

class SecondOpinionApi {
  SecondOpinionApi(this.http);

  final JsonHttp http;
  static const _v = '/v1/secondopinion';
  static const page = 20;

  String _e(String id) => '$_v/escalations/${Uri.encodeComponent(id)}';

  Future<Opinion> ask({required String question, String contextKind = 'other', String? contextId, String? groupId,
      int? deadlineMinutes, bool confidential = true, List<String> excludeInstitutions = const []}) async =>
    Opinion.fromJson(obj(await http.post('$_v/escalations', body: {'question': question, 'context_kind': contextKind,
      'context_id': ?contextId, 'group_id': ?groupId, 'deadline_minutes': ?deadlineMinutes,
      'confidential': confidential,
      if (excludeInstitutions.isNotEmpty) 'exclude_institutions': excludeInstitutions})));

  Future<(List<Opinion>, bool)> _page(String path, int offset) async {
    final rows = objList(await http.get('$_v/$path', query: {'limit': page, 'offset': offset}));
    return ([for (final r in rows) Opinion.fromJson(r)], rows.length >= page);
  }

  Future<(List<Opinion>, bool)> mine(int offset) => _page('escalations/mine', offset);

  Future<(List<Opinion>, bool)> inbox(int offset) => _page('inbox', offset);

  Future<Opinion> get(String id) async => Opinion.fromJson(obj(await http.get(_e(id))));

  Future<List<({String action, DateTime? at})>> history(String id) async => [
    for (final r in objList(await http.get('${_e(id)}/audit'))) (action: str(r['action']), at: date(r['at']))];

  Future<void> claim(String id, {required bool agree}) =>
    http.post('${_e(id)}/claim', body: {'agree_confidentiality': agree});

  Future<void> decline(String id) => http.post('${_e(id)}/decline');

  Future<void> release(String id) => http.post('${_e(id)}/release');

  Future<void> answer(String id, String text, {double? confidence, List<String> references = const []}) =>
    http.post('${_e(id)}/answer', body: {'text': text, 'confidence': ?confidence, 'references': references});

  Future<void> decide(String id, {required bool accepted, String reason = ''}) =>
    http.post('${_e(id)}/accept', body: {'accepted': accepted, 'reason': reason});

  /// The rating alone names nobody; `showName` also sends a signed thank-you.
  Future<void> helpful(String id, bool yes, {bool showName = false}) =>
    http.post('${_e(id)}/helpful', body: {'helpful': yes, 'show_name': showName});

  Future<void> cancel(String id) => http.post('${_e(id)}/cancel');

  Future<void> report(String id, String reason, String details) =>
    http.post('${_e(id)}/report', body: {'reason': reason, 'details': details});

  /// Null: the member has not opted in as an expert.
  Future<ExpertProfile?> expert() async {
    try {
      return ExpertProfile.fromJson(obj(await http.get('$_v/expert')));
    } on AgoraApiException catch (e) {
      if (e.statusCode == 404) return null;
      rethrow;
    }
  }

  Future<ExpertProfile> saveExpert({required List<String> fields, required bool available, required String note,
      required String institution, required bool confidential, required int weeklyCap}) async =>
    ExpertProfile.fromJson(obj(await http.put('$_v/expert', body: {'fields': fields, 'available': available,
      'availability_note': note, 'institution': institution, 'accepts_confidential': confidential,
      'weekly_cap': weeklyCap})));

  Future<void> leaveExperts() => http.delete('$_v/expert');
}
