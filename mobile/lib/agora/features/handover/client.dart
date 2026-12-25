/// Handover ("Unfinished Business") over `/v1/handover` (services/agora/modules/handover/router.py).
library;

import '../../api/json_http.dart';

const _v = '/v1/handover';
String _e(String id) => Uri.encodeComponent(id);
String _iv(String id) => '$_v/interviews/${_e(id)}';
String _pr(String id) => '$_v/stalled/${_e(id)}';
String _gr(String id) => '$_v/groups/${_e(id)}';

class HandoverSummary {
  HandoverSummary.fromJson(Json j)
    : id = str(j['id']), groupId = str(j['group_id']), groupName = str(j['group_name']), title = str(j['title']),
      status = str(j['status']), answered = integer(obj(j['progress'])['answered']),
      total = integer(obj(j['progress'])['total']), filed = boolean(j['filed']);

  final String id, groupId, groupName, title, status;
  final int answered, total;
  final bool filed;

  String get statusLine => status == 'declined' ? 'Discarded'
    : filed ? 'Filed with the group'
    : status == 'review' ? 'Draft ready for you to check'
    : '$answered of $total questions answered';
}

class Turn {
  Turn.fromJson(Json j)
    : n = integer(j['n']), question = str(j['q']), answer = strOrNull(j['a']), followUp = j['kind'] == 'followup';

  final int n;
  final String question;
  final String? answer;
  final bool followUp;
}

class Handover {
  Handover.fromJson(Json j)
    : id = str(j['id']), groupId = str(j['group_id']), groupName = str(j['group_name']), title = str(j['title']),
      status = str(j['status']), answered = integer(obj(j['progress'])['answered']),
      total = integer(obj(j['progress'])['total']), current = j['current'] == null ? null : integer(j['current']),
      savedAnswer = str(j['saved_answer']), turns = [for (final t in objList(j['turns'])) Turn.fromJson(t)],
      aiAllowed = boolean(obj(j['ai'])['allowed']), aiAvailable = boolean(obj(j['ai'])['available']),
      aiReason = str(obj(j['ai'])['reason']), aiNote = strOrNull(j['ai_note']), draft = strOrNull(j['draft']),
      draftByAi = boolean(j['draft_by_ai']), version = integer(j['version']),
      versions = [for (final v in objList(j['versions'])) (integer(v['version']), str(v['source']))],
      filedVersion = j['filed'] == null ? null : integer(obj(j['filed'])['version']),
      filedText = j['filed'] == null ? null : str(obj(j['filed'])['text']),
      filedAt = strOrNull(obj(j['filed'])['at']);

  final String id, groupId, groupName, title, status, savedAnswer, aiReason;
  final int answered, total, version;
  final int? current, filedVersion;
  final List<Turn> turns;
  final bool aiAllowed, aiAvailable, draftByAi;
  final String? aiNote, draft, filedText, filedAt;
  final List<(int, String)> versions;

  bool get discarded => status == 'declined';
}

class GroupHandover {
  GroupHandover.fromJson(Json j)
    : id = str(j['id']), title = str(j['title']), document = str(j['document']), draftByAi = boolean(j['draft_by_ai']),
      approvedAt = strOrNull(j['approved_at']), canRemove = boolean(j['can_remove']);

  final String id, title, document;
  final bool draftByAi, canRemove;
  final String? approvedAt;
}

class ProjectMatch {
  ProjectMatch.fromJson(Json j)
    : id = str(j['id']), userId = str(j['user_id']), name = str(j['name']), status = str(j['status']),
      terms = strOrNull(j['terms']);

  final String id, userId, name, status;
  final String? terms;
}

class Project {
  Project.fromJson(Json j)
    : id = str(j['id']), title = str(j['title']), summary = str(j['summary']), skills = strList(j['skills']),
      credit = str(j['credit_offered']), status = str(j['status']), onBoard = boolean(j['on_board']),
      offeredCount = integer(j['offered_count']), canManage = boolean(j['can_manage']),
      newOffers = integer(j['new_offers']),
      matches = [for (final m in objList(j['matches'])) ProjectMatch.fromJson(m)];

  final String id, title, summary, credit, status;
  final List<String> skills;
  final bool onBoard, canManage;
  final int offeredCount, newOffers;
  final List<ProjectMatch> matches;
}

class FinishOffer {
  FinishOffer.fromJson(Json j)
    : id = str(j['id']), status = str(j['status']), teaser = str(j['teaser']), credit = str(j['credit_offered']),
      terms = strOrNull(j['terms']), termsVersion = integer(j['terms_version']), title = strOrNull(j['title']),
      summary = str(j['summary']), groupName = strOrNull(j['group_name']), notice = strOrNull(j['notice']),
      contactId = strOrNull(obj(j['contact'])['user_id']), contactName = str(obj(j['contact'])['display_name']);

  final String id, status, teaser, credit, summary, contactName;
  final int termsVersion;
  final String? terms, title, groupName, notice, contactId;
}

class Listing {
  Listing.fromJson(Json j)
    : id = str(j['id']), teaser = str(j['teaser']), credit = str(j['credit_offered']),
      myStatus = strOrNull(j['my_status']);

  final String id, teaser, credit;
  final String? myStatus;
}

class HandoverClient {
  HandoverClient(this.http);

  final JsonHttp http;

  Future<List<HandoverSummary>> mine() async =>
    [for (final h in objList(await http.get('$_v/interviews'))) HandoverSummary.fromJson(h)];

  Future<Handover> start(String groupId) async =>
    Handover.fromJson(obj(await http.post('$_v/interviews', body: {'group_id': groupId})));

  /// A group admin asks a member to write one; returns the member's name.
  Future<String> ask(String groupId, String personId) async => str(obj(
    await http.post('$_v/interviews', body: {'group_id': groupId, 'person_id': personId}))['person']);

  Future<Handover> _one(Future<Object?> answer) async => Handover.fromJson(obj(await answer));

  Future<Handover> get(String id) => _one(http.get(_iv(id)));
  Future<void> remove(String id) => http.delete(_iv(id));
  Future<Handover> setAi(String id, bool use) => _one(http.put('${_iv(id)}/ai', body: {'use_ai': use}));
  Future<void> save(String id, int turn, String text) =>
    http.put('${_iv(id)}/saved', body: {'turn': turn, 'text': text});
  Future<Handover> answer(String id, int turn, String text) =>
    _one(http.post('${_iv(id)}/answer', body: {'text': text, 'turn': turn}));
  Future<Handover> skip(String id, int turn) => _one(http.post('${_iv(id)}/skip', body: {'turn': turn}));
  Future<Handover> editAnswer(String id, int n, String text) =>
    _one(http.put('${_iv(id)}/turns/$n', body: {'text': text}));
  Future<Handover> makeDraft(String id) => _one(http.post('${_iv(id)}/draft'));
  Future<Handover> saveDraft(String id, String text, int version) =>
    _one(http.put('${_iv(id)}/draft', body: {'text': text, 'version': version}));
  Future<Handover> restore(String id, int version) => _one(http.post('${_iv(id)}/versions/$version/restore'));
  Future<Handover> file(String id, int version) =>
    _one(http.post('${_iv(id)}/decide', body: {'approve': true, 'version': version}));

  Future<List<GroupHandover>> documents(String groupId) async =>
    [for (final d in objList(await http.get('${_gr(groupId)}/handovers'))) GroupHandover.fromJson(d)];
  Future<void> withdraw(String groupId, String id) => http.delete('${_gr(groupId)}/handovers/${_e(id)}');

  Future<List<Project>> projects(String groupId) async =>
    [for (final p in objList(await http.get('${_gr(groupId)}/stalled'))) Project.fromJson(p)];
  Future<void> listProject(String groupId, {required String title, required String summary,
      required List<String> skills, required String credit, required bool rightsConfirmed, required bool onBoard}) =>
    http.post('${_gr(groupId)}/stalled', body: {'title': title, 'summary': summary, 'skills': skills,
      'credit_offered': credit, 'rights_confirmed': rightsConfirmed, 'on_board': onBoard});
  Future<Project> findPeople(String id) async => Project.fromJson(obj(await http.post('${_pr(id)}/match')));
  Future<void> closeProject(String id) => http.post('${_pr(id)}/close');
  Future<void> reopen(String id) => http.post('${_pr(id)}/reopen');
  Future<void> sendTerms(String id, String matchId, String terms) =>
    http.post('${_pr(id)}/matches/${_e(matchId)}/terms', body: {'terms': terms});
  Future<void> declineMatch(String id, String matchId) => http.post('${_pr(id)}/matches/${_e(matchId)}/decline');

  Future<List<Listing>> board() async =>
    [for (final l in objList(await http.get('$_v/board'))) Listing.fromJson(l)];
  Future<void> offerToFinish(String projectId) => http.post('$_v/board/${_e(projectId)}/offer');
  Future<List<FinishOffer>> offers() async =>
    [for (final o in objList(await http.get('$_v/offers'))) FinishOffer.fromJson(o)];
  Future<FinishOffer> interest(String matchId, bool interested) async => FinishOffer.fromJson(obj(
    await http.post('$_v/offers/${_e(matchId)}/interest', body: {'interested': interested})));
  Future<FinishOffer> answerTerms(String matchId, bool accept, int termsVersion) async => FinishOffer.fromJson(obj(
    await http.post('$_v/offers/${_e(matchId)}/accept', body: {'accept': accept, 'terms_version': termsVersion})));
}
