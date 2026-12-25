/// `/v1/surveys` (services/agora/modules/surveys/{router,taking,results,social}.py). The phone publishes free
/// group polls only: it has no route here that pays.
library;

import 'common.dart';

const questionTypes = {'single': 'Pick one', 'multi': 'Pick several', 'scale': 'Scale', 'number': 'Number',
  'text': 'Written answer', 'attention': 'Attention check'};

class Question {
  Question(Json j) : id = str(j['id']), type = str(j['type']), text = str(j['text']),
    required = j['required'] != false, options = strList(j['options']), min = j['min'] as num?,
    max = j['max'] as num?, labels = strList(j['labels']), expected = strOrNull(j['expected']);
  final String id, type, text;
  final bool required;
  final List<String> options, labels;
  final num? min, max;
  final String? expected;
}

/// A survey as a row, as the person answering sees it, or as its owner does.
class Survey {
  Survey(Json j) : id = str(j['id']), title = str(j['title']), description = str(j['description']),
    audience = str(j['audience']), by = str(j['by']), groupId = strOrNull(j['group_id']),
    status = str(j['status']), sponsored = boolean(j['sponsored']), canWithdraw = boolean(j['can_withdraw']),
    questionCount = j['questions'] is int ? j['questions'] as int : objList(j['questions']).length,
    questions = [for (final q in objList(j['questions'])) Question(q)], consent = str(j['consent_text']),
    privacy = str(j['privacy']), rawExport = boolean(j['raw_export']), ethics = obj(j['ethics']),
    retentionDays = integer(j['retention_days']), closesAt = date(j['closes_at']);
  final String id, title, description, audience, by, status, consent, privacy;
  final String? groupId;
  final bool sponsored, canWithdraw, rawExport;
  final int questionCount, retentionDays;
  final List<Question> questions;
  final Json ethics;
  final DateTime? closesAt;

  bool get isPoll => audience == 'group';
}

class QuestionResult {
  QuestionResult(Json j) : type = str(j['type']), text = str(j['text']), answered = integer(j['answered']),
    cells = [for (final c in objList(j['options']))
      (str(c['option']), c['count'] == null ? null : integer(c['count']), str(c['label']))],
    mean = j['mean'] as num?, median = j['median'] as num?, q1 = j['q1'] as num?, q3 = j['q3'] as num?,
    texts = strList(j['answers']), withheld = boolean(j['withheld']);
  final String type, text;
  final int answered;

  /// (option, count or null when hidden, the word shown instead).
  final List<(String, int?, String)> cells;
  final num? mean, median, q1, q3;
  final List<String> texts;
  final bool withheld;
}

class Results {
  Results(Json j) : released = boolean(j['released']), message = str(j['message']),
    responses = integer(j['responses']), leftOut = boolean(j['left_out']),
    questions = [for (final q in objList(j['questions'])) QuestionResult(q)];
  final bool released, leftOut;
  final String message;
  final int responses;
  final List<QuestionResult> questions;
}

class SurveyComment {
  SurveyComment(Json j) : id = str(j['id']), author = str(j['author']), text = str(j['text']),
    mine = boolean(j['mine']), createdAt = date(j['created_at']);
  final String id, author, text;
  final bool mine;
  final DateTime? createdAt;
}

class Reactions {
  Reactions(Json j) : likes = integer(j['likes']), dislikes = integer(j['dislikes']), mine = str(j['mine'], 'none');
  final int likes, dislikes;
  final String mine;
}

class SurveyPrefs {
  SurveyPrefs(Json j) : optedIn = boolean(j['opted_in']), showSponsored = j['show_sponsored'] != false;
  final bool optedIn, showSponsored;
}

class SurveysApi {
  SurveysApi(this.http);
  final JsonHttp http;
  static const _v = '/v1/surveys';
  String _s(String id, [String tail = '']) => '$_v/${seg(id)}$tail';
  Future<List<Survey>> _list(String path) async => [for (final s in objList(await http.get(path))) Survey(s)];

  Future<SurveyPrefs> prefs() async => SurveyPrefs(obj(await http.get('$_v/prefs')));
  Future<SurveyPrefs> setPrefs({bool? optedIn, bool? showSponsored}) async => SurveyPrefs(obj(await http.put(
    '$_v/prefs', body: {'opted_in': ?optedIn, 'show_sponsored': ?showSponsored})));

  Future<List<Survey>> available() => _list('$_v/available');
  Future<List<Survey>> answered() => _list('$_v/answered');
  Future<List<Survey>> mine() => _list('$_v/mine');

  Future<Survey> take(String id) async => Survey(obj(await http.get(_s(id, '/take'))));
  Future<void> answer(String id, {required bool consent, required Map<String, Object> answers}) =>
    http.post(_s(id, '/answers'), body: {'consent': consent, 'answers': answers});
  Future<void> withdrawAnswers(String id) => http.delete(_s(id, '/answers/mine'));

  /// Survey reports take free words; the server files them with the moderators.
  Future<void> report(String id, String reason) => http.post(_s(id, '/report'), body: {'reason': reason});

  Future<Reactions> reaction(String id) async => Reactions(obj(await http.get(_s(id, '/reaction'))));
  Future<Reactions> react(String id, String value) async =>
    Reactions(obj(await http.post(_s(id, '/reaction'), body: {'value': value})));
  Future<List<SurveyComment>> comments(String id) async =>
    [for (final c in objList(await http.get(_s(id, '/comments')))) SurveyComment(c)];
  Future<void> addComment(String id, String text) => http.post(_s(id, '/comments'), body: {'text': text});
  Future<void> removeComment(String commentId) => http.delete('$_v/comments/${seg(commentId)}');
  Future<void> reportComment(String commentId, String reason) =>
    http.post('$_v/comments/${seg(commentId)}/report', body: {'reason': reason});

  // ---- my group polls ------------------------------------------------------

  Future<Survey> owned(String id) async => Survey(obj(await http.get(_s(id))));
  Future<Survey> createPoll({required String groupId, required String title, required String description,
      required List<Json> questions}) async => Survey(obj(await http.post(_v, body: {'audience': 'group',
        'group_id': groupId, 'title': title, 'description': description, 'questions': questions})));
  Future<void> updatePoll(String id, {required String title, required String description,
      required List<Json> questions}) =>
    http.patch(_s(id), body: {'title': title, 'description': description, 'questions': questions});
  /// Only ever called for a group poll, which is free.
  Future<void> publishPoll(String id) => http.post(_s(id, '/publish'));
  Future<void> close(String id) => http.post(_s(id, '/close'));
  Future<void> extend(String id, int days) => http.post(_s(id, '/extend'), body: {'days': days});
  Future<void> remove(String id) => http.delete(_s(id));
  Future<Results> results(String id) async => Results(obj(await http.get(_s(id, '/results'))));
}
