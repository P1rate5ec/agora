/// Every call of the four clients against the API's own description (the file the web contract test uses): the
/// path and method exist, query names are known, and the body has every required field and nothing else.
library;

import 'dart:convert';
import 'dart:io';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:zulip/agora/api/json_http.dart';
import 'package:zulip/agora/auth/token_provider.dart';
import 'package:zulip/agora/social/api/business_api.dart';
import 'package:zulip/agora/social/api/settleit_api.dart';
import 'package:zulip/agora/social/api/surveys_api.dart';
import 'package:zulip/agora/social/api/tickles_api.dart';

final _spec = obj(jsonDecode(File('../web/src/lib/__tests__/fixtures/openapi.json').readAsStringSync()));

Json _resolve(Json schema) {
  final ref = schema[r'$ref'];
  if (ref is String) return obj(obj(obj(_spec['components'])['schemas'])[ref.split('/').last]);
  return schema;
}

void checkAgainstSpec(http.Request r) {
  final paths = obj(_spec['paths']);
  final matches = [for (final p in paths.keys)
    if (RegExp('^${p.replaceAll(RegExp(r'\{[^}]+\}'), '[^/]+')}\$').hasMatch(r.url.path)) p];
  // A literal route (e.g. /surveys/mine) wins over a template.
  matches.sort((a, b) => '{'.allMatches(a).length.compareTo('{'.allMatches(b).length));
  final method = r.method.toLowerCase();
  final path = matches.where((p) => obj(paths[p]).containsKey(method)).firstOrNull;
  if (path == null) fail('${r.method} ${r.url.path} is not a route of the API');
  final op = obj(obj(paths[path])[method]);
  final known = {for (final p in objList(op['parameters'])) if (p['in'] == 'query') str(p['name'])};
  for (final q in r.url.queryParameters.keys) {
    if (!known.contains(q)) fail('${r.method} $path has no query "$q"');
  }
  final content = obj(obj(obj(op['requestBody'])['content'])['application/json']);
  if (content.isEmpty) {
    if (r.body.isNotEmpty) fail('${r.method} $path takes no body, got ${r.body}');
    return;
  }
  if (r.body.isEmpty) fail('${r.method} $path needs a body');
  final schema = _resolve(obj(content['schema']));
  final props = obj(schema['properties']);
  final body = obj(jsonDecode(r.body));
  for (final k in body.keys) {
    if (!props.containsKey(k)) fail('${r.method} $path has no field "$k"');
  }
  for (final k in strList(schema['required'])) {
    if (!body.containsKey(k)) fail('${r.method} $path is missing "$k"');
  }
}

void main() {
  final sent = <http.Request>[];
  late JsonHttp http_;
  setUp(() {
    sent.clear();
    http_ = JsonHttp(baseUrl: Uri.parse('http://api.test'), tokens: DevTokenProvider('dev:a'),
      client: MockClient((r) async {
        sent.add(r);
        return http.Response('{}', 200);
      }));
  });

  String last() => '${sent.last.method} ${sent.last.url.path}';
  Object? body() => jsonDecode(sent.last.body);

  test('tickles', () async {
    final api = TicklesApi(http_);
    await api.list();
    await api.get('t1');
    await api.create(groupId: 'g1', title: 'What if', premise: '', kind: 'hypothetical', visibility: 'private');
    await api.proposals('t1', offset: 50);
    await api.propose('t1', 'Next', parentCanonId: 'c1', branchName: 'Loud');
    check(body()).isA<Map<String, Object?>>().deepEquals({'text': 'Next', 'parent_canon_id': 'c1', 'branch_name': 'Loud'});
    await api.propose('t1', 'Again', replacesCanonId: 'c1');
    await api.propose('t1', 'More', branchId: 'b1');
    await api.editProposal('p1', 'x');
    await api.withdraw('p1');
    await api.vote('p1', 'clear');
    check(last()).equals('POST /v1/tickles/proposals/p1/vote');
    check(body()).isA<Map<String, Object?>>().deepEquals({'vote': 'clear'});
    await api.rate('t1', 40);
    await api.addEvidence('t1', url: 'https://a.example', title: 'Ice', note: '', direction: 'toward');
    await api.weigh('e1', 'weak');
    await api.dropEvidence('e1');
    await api.report('canon', 'c1', 'spam', 'ads');
    check(body()).isA<Map<String, Object?>>().deepEquals({'target': 'canon', 'target_id': 'c1', 'reason': 'spam', 'details': 'ads'});
    sent.forEach(checkAgainstSpec);
    check(sent.length).equals(15);
  });

  test('settle it', () async {
    final api = SettleApi(http_);
    await api.list();
    await api.get('d1');
    await api.create('u2', 'Does it?');
    await api.respondInvite('d1', true);
    await api.withdraw('d1');
    await api.keepRunning('d1');
    await api.claim('d1', claim: 'a', prediction: 'b', wouldChangeMind: 'c');
    check(body()).isA<Map<String, Object?>>().deepEquals({'claim': 'a', 'prediction': 'b', 'would_change_mind': 'c'});
    await api.propose('d1', protocol: 'Ten runs each.', outcomes: {'supports_a': 'x', 'supports_b': 'y'},
      inconclusive: 'Noise');
    await api.sign('d1', 3);
    check(body()).isA<Map<String, Object?>>().deepEquals({'version': 3});
    await api.unsign('d1');
    await api.candidates('d1', 'ice');
    await api.proposeRunner('d1', 'u7');
    check(body()).isA<Map<String, Object?>>().deepEquals({'lab_user_id': 'u7'}); // never a fee from the phone
    await api.approveRunner('d1');
    await api.rejectRunner('d1');
    await api.answerRun('d1', false);
    await api.stepDown('d1');
    await api.submitResult('d1', outcome: 'supports_a', observations: 'Rose', evidenceUrl: '');
    await api.answerResult('d1', 'contested', 'Too few runs');
    await api.addResponse('d1', 'Noted');
    await api.publish('d1', false);
    sent.forEach(checkAgainstSpec);
    check(sent.length).equals(20);
  });

  test('surveys', () async {
    final api = SurveysApi(http_);
    await api.prefs();
    await api.setPrefs(optedIn: true);
    check(body()).isA<Map<String, Object?>>().deepEquals({'opted_in': true});
    await api.available();
    await api.answered();
    await api.mine();
    await api.take('s1');
    await api.answer('s1', consent: true, answers: {'q1': 'Monday', 'q3': 4});
    check(body()).isA<Map<String, Object?>>().deepEquals({'consent': true, 'answers': {'q1': 'Monday', 'q3': 4}});
    await api.withdrawAnswers('s1');
    await api.report('s1', 'misleading');
    await api.reaction('s1');
    await api.react('s1', 'none');
    await api.comments('s1');
    await api.addComment('s1', 'hi');
    await api.removeComment('c1');
    await api.reportComment('c1', 'rude');
    await api.owned('s1');
    await api.createPoll(groupId: 'g1', title: 'Day?', description: '', questions: [
      {'type': 'single', 'text': 'Day?', 'required': true, 'options': ['a', 'b']}]);
    check(obj(body())['audience']).equals('group'); // the phone makes group polls only
    await api.updatePoll('s1', title: 'Day?', description: '', questions: []);
    await api.publishPoll('s1');
    await api.close('s1');
    await api.extend('s1', 7);
    await api.remove('s1');
    await api.results('s1');
    sent.forEach(checkAgainstSpec);
    check(sent.length).equals(23);
  });

  test('business', () async {
    final api = BusinessApi(http_);
    await api.directory(q: 'soil', kind: 'startup', offset: 30);
    await api.org('terra');
    await api.report('terra', 'scam', '');
    await api.briefs();
    await api.raiseHand('br1', 'I can');
    await api.withdrawHand('h1');
    await api.me();
    await api.setOptIn({'pilot', 'hiring'});
    check(body()).isA<Map<String, Object?>>().deepEquals({'categories': ['hiring', 'pilot'], 'paused': false});
    await api.stopAll();
    await api.mute('terra', true);
    await api.answerIntro('in1', false);
    await api.answerSeat('se1', true);
    await api.peekInvite('codecodecode');
    await api.redeemInvite('codecodecode');
    check(last()).equals('POST /v1/business/invites/redeem');
    sent.forEach(checkAgainstSpec);
    check(sent.length).equals(14);
    // Nothing that costs money has a call.
    check(sent.where((r) => r.url.path.contains('plan'))).isEmpty();
  });
}
