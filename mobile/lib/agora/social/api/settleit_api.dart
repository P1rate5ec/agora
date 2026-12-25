/// `/v1/settleit` (services/agora/modules/settleit/{router,view}.py).
library;

import 'common.dart';

class Claim {
  Claim(Json j) : claim = str(j['claim']), prediction = str(j['prediction']),
    wouldChangeMind = str(j['would_change_mind']), submitted = boolean(j['submitted']),
    hidden = boolean(j['hidden']), revised = boolean(j['revised']);
  final String claim, prediction, wouldChangeMind;
  final bool submitted, hidden, revised;
}

class SettleTest {
  SettleTest(Json j) : version = integer(j['version']), protocol = str(j['protocol']),
    outcomes = {for (final e in obj(j['outcomes']).entries) e.key: str(e.value)},
    proposedBy = strOrNull(j['proposed_by']), signedBy = strList(j['signed_by']),
    fingerprint = strOrNull(j['sealed_sha256']), agreement = strOrNull(j['agreement']);
  final int version;
  final String protocol;
  final Map<String, String> outcomes;
  final String? proposedBy, fingerprint;

  /// Of the test and both claims as shown; sent back with a signature, so nobody signs words that changed meanwhile.
  final String? agreement;
  final List<String> signedBy;
}

class SettleResult {
  SettleResult(Json j) : outcome = str(j['outcome']), meaning = str(j['outcome_means']),
    observations = str(j['observations']), evidenceUrl = str(j['evidence_url']), standing = str(j['standing']),
    answerBy = date(j['answer_by']), answers = {for (final e in obj(j['answers']).entries)
      e.key: (str(obj(e.value)['verdict']), str(obj(e.value)['reason']))};
  final String outcome, meaning, observations, evidenceUrl, standing;
  final DateTime? answerBy;

  /// Slot (A or B) to (verdict, reason).
  final Map<String, (String, String)> answers;
}

class Dispute {
  Dispute(Json j) : id = str(j['id']), topic = str(j['topic']), status = str(j['status']),
    partyA = str(j['party_a_id']), partyB = str(j['party_b_id']), you = str(j['you']),
    names = {for (final e in obj(j['names']).entries) e.key: strOrNull(e.value)},
    runnerIs = strOrNull(j['runner_is']), hasFee = j['fee'] != null, deadline = date(j['deadline_at']),
    overdue = boolean(j['overdue']), stopAskedBy = strOrNull(j['cancel_requested_by']),
    actions = strList(j['actions']).toSet(), turn = str(j['turn']), waitingOn = strList(j['waiting_on']),
    consents = strList(j['publish_consent']).length, claims = {
      for (final e in obj(obj(j['page'])['claims_and_predictions']).entries) e.key: Claim(obj(e.value))},
    proposed = obj(j['page'])['proposed_test'] == null ? null : SettleTest(obj(obj(j['page'])['proposed_test'])),
    agreed = obj(j['page'])['agreed_test'] == null ? null : SettleTest(obj(obj(j['page'])['agreed_test'])),
    result = obj(j['page'])['result'] == null ? null : SettleResult(obj(obj(j['page'])['result'])),
    responses = [for (final r in objList(obj(j['page'])['responses'])) (str(r['party']), str(r['text']))],
    note = str(obj(j['page'])['note']);

  final String id, topic, status, partyA, partyB, you, turn, note;
  final Map<String, String?> names;
  final String? runnerIs, stopAskedBy;
  final bool hasFee, overdue;
  final DateTime? deadline;
  final Set<String> actions;
  final List<String> waitingOn;
  final int consents;
  final Map<String, Claim> claims;
  final SettleTest? proposed, agreed;
  final SettleResult? result;
  final List<(String, String)> responses;

  /// The other party's slot, for a party.
  String get them => you == 'A' ? 'B' : 'A';

  String name(String? slot) => slot == you ? 'You' : names[slot] ?? (slot == 'runner' ? 'The runner' : 'Party $slot');
}

class SettleApi {
  SettleApi(this.http);
  final JsonHttp http;
  static const _v = '/v1/settleit/disputes';
  String _d(String id, [String tail = '']) => '$_v/${seg(id)}$tail';

  Future<List<Dispute>> list({int limit = 100}) async =>
    [for (final d in objList(await http.get(_v, query: {'limit': limit}))) Dispute(d)];

  Future<Dispute> get(String id) async => Dispute(obj(await http.get(_d(id))));

  Future<Dispute> create(String otherUserId, String topic) async =>
    Dispute(obj(await http.post(_v, body: {'other_user_id': otherUserId, 'topic': topic})));

  Future<void> respondInvite(String id, bool accept) => http.post(_d(id, '/respond'), body: {'accept': accept});

  /// Walk away; while a test runs, ask the other side to stop (or agree to).
  Future<void> withdraw(String id) => http.post(_d(id, '/withdraw'));

  Future<void> keepRunning(String id) => http.post(_d(id, '/keep-running'));

  Future<void> claim(String id, {required String claim, required String prediction,
      required String wouldChangeMind}) => http.put(_d(id, '/claim'),
    body: {'claim': claim, 'prediction': prediction, 'would_change_mind': wouldChangeMind});

  Future<void> propose(String id, {required String protocol, required Map<String, String> outcomes,
      required String inconclusive}) => http.post(_d(id, '/tests'),
    body: {'protocol': protocol, 'success_criteria': outcomes, 'inconclusive_criteria': inconclusive});

  Future<void> sign(String id, int version, [String? agreement]) =>
    http.post(_d(id, '/sign'), body: {'version': version, 'agreement': ?agreement});

  /// Sends the published record to Agora's moderators.
  Future<void> report(String id, String details) =>
    http.post('/v1/settleit/reports/${seg(id)}', body: {'details': details});

  Future<void> unsign(String id) => http.delete(_d(id, '/sign'));

  /// (user id, name, why) of people with no tie to either side.
  Future<List<(String, String, String)>> candidates(String id, String q) async => [
    for (final c in objList(await http.get(_d(id, '/lab-candidates'), query: {'q': q.isEmpty ? null : q})))
      (str(c['user_id']), str(c['display_name']), str(c['why']))];

  /// No fee from the phone: paid runs are arranged on the website.
  Future<void> proposeRunner(String id, String userId) => http.post(_d(id, '/lab'), body: {'lab_user_id': userId});

  Future<void> approveRunner(String id) => http.post(_d(id, '/lab/approve'));
  Future<void> rejectRunner(String id) => http.post(_d(id, '/lab/reject'));
  Future<void> answerRun(String id, bool accept) => http.post(_d(id, '/lab/answer'), body: {'accept': accept});
  Future<void> stepDown(String id) => http.post(_d(id, '/lab/step-down'));

  Future<void> submitResult(String id, {required String outcome, required String observations,
      required String evidenceUrl}) => http.post(_d(id, '/result'),
    body: {'outcome': outcome, 'observations': observations, 'evidence_url': evidenceUrl});

  /// [verdict]: acknowledged or contested (which needs a reason).
  Future<void> answerResult(String id, String verdict, [String reason = '']) =>
    http.post(_d(id, '/result/answer'), body: {'verdict': verdict, 'reason': reason});

  Future<void> addResponse(String id, String text) => http.post(_d(id, '/responses'), body: {'text': text});

  Future<void> publish(String id, bool on) => http.put(_d(id, '/publish'), body: {'publish': on});
}
