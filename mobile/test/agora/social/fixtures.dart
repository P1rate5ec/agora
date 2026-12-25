/// A server with something on every screen of Tickles, Settle It, Surveys and Business, and the pieces to pump them.
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/services.dart';
import 'package:zulip/agora/theme.dart';

import '../fake_http.dart';

const when = '2027-01-20T10:00:00Z';
const modules = ['tickles', 'settleit', 'surveys', 'business'];

Map<String, Object?> tickleJson({bool archived = false, String kind = 'scifi_real'}) => {'id': 't1',
  'group_id': 'g1', 'group_name': 'Bayes club', 'title': 'What if glaciers could talk?',
  'premise': 'Every glacier keeps a diary of the air.', 'kind': kind, 'visibility': 'private',
  'status': archived ? 'archived' : 'open', 'is_member': true, 'archived': archived, 'threshold': 2,
  'member_count': 3, 'can_manage': true,
  'canon': [
    {'id': 'c1', 'position': 1, 'text': 'They speak once a century.', 'author_name': 'Bob Reyes', 'by_agent': false,
      'branch_id': null, 'removed': false, 'hidden': false, 'history': [{'revision': 1, 'text': 'They hum.'}]},
    {'id': 'c2', 'position': 2, 'text': 'The first word is "slow".', 'author_name': 'Scribe', 'by_agent': true,
      'branch_id': 'b1', 'removed': false, 'hidden': false, 'history': <Object>[]},
    {'id': 'c3', 'position': 3, 'text': '', 'by_agent': false, 'branch_id': null, 'removed': true, 'hidden': false,
      'history': <Object>[]}],
  'branches': [{'id': 'b1', 'name': 'Loud ice', 'from_canon_id': 'c1'}],
  'reality_meter': {'median': 30.0, 'count': 2}, 'my_rating': 40,
  'evidence': [{'id': 'e1', 'url': 'https://example.org/a-rather-long-address/about-ice-acoustics',
    'title': 'Ice acoustics', 'note': 'Recordings', 'direction': 'toward', 'added_by': 'u2', 'holds': 1, 'weak': 0,
    'my_verdict': null}]};

Map<String, Object?> proposalJson(String id, {String status = 'open', bool mine = false, String? myVote}) => {'id': id,
  'text': mine ? 'They answer in avalanches.' : 'They only speak at night.', 'status': status,
  'close_reason': status == 'open' ? null : 'outvoted', 'by_agent': false, 'proposer_name': 'Bob Reyes',
  'parent_canon_id': null, 'branch_id': null, 'branch_name': null, 'replaces_canon_id': null, 'yes': 1, 'no': 0,
  'threshold': 2, 'member_count': 3, 'my_vote': myVote, 'expires_at': when, 'can_vote': status == 'open',
  'mine': mine, 'can_remove': false};

/// [actions] and [status] drive which steps show; [turn] whose move it is.
Map<String, Object?> disputeJson({String status = 'negotiating', List<String> actions = const ['write_claim',
    'propose_test', 'sign', 'withdraw'], String turn = 'you', String you = 'A', bool fee = false,
    bool otherHidden = false, String? runner}) => {
  'id': 'd1', 'topic': 'Does the higher temperature change the yield?', 'status': status, 'party_a_id': 'u1',
  'party_b_id': 'u2', 'lab_user_id': runner == null ? null : 'u7', 'you': you,
  'names': {'A': 'Ada Byron', 'B': 'Bob Reyes', 'runner': runner == null ? null : 'Dana Kim'},
  'runner_is': runner, 'fee': fee ? {'amount_minor': 5000, 'currency': 'CAD'} : null, 'deadline_at': when,
  'overdue': false, 'cancel_requested_by': null, 'actions': actions, 'waiting_on': ['A'], 'turn': turn,
  'publish_consent': <Object>[], 'escrow_note': '',
  'page': {
    'claims_and_predictions': {
      'A': {'claim': 'It does.', 'prediction': '5% more', 'would_change_mind': 'No difference', 'submitted': true,
        'hidden': false, 'revised': false},
      'B': {'claim': otherHidden ? '' : 'It does not.', 'prediction': otherHidden ? '' : 'Same',
        'would_change_mind': otherHidden ? '' : 'A clear rise', 'submitted': true, 'hidden': otherHidden,
        'revised': false}},
    'proposed_test': status == 'negotiating' && !otherHidden ? {'version': 2,
      'protocol': 'Ten runs at each temperature.', 'outcomes': {'supports_a': 'Rise above 3%',
        'supports_b': 'Rise below 1%', 'inconclusive': 'Between'}, 'proposed_by': 'B', 'signed_by': ['B']} : null,
    'agreed_test': const {'negotiating', 'invited'}.contains(status) ? null : {'version': 2,
      'protocol': 'Ten runs at each temperature.', 'outcomes': {'supports_a': 'Rise above 3%',
        'supports_b': 'Rise below 1%', 'inconclusive': 'Between'}, 'sealed_sha256': 'ab' * 32, 'seal_id': null},
    'result': status != 'resulted' ? null : {'outcome': 'supports_a', 'outcome_means': 'Rise above 3%',
      'observations': 'Yield rose 4%.', 'evidence_url': 'https://example.org/data', 'standing': 'waiting',
      'answers': {'B': {'verdict': 'contested', 'reason': 'Only nine runs.'}}, 'answer_by': when},
    'responses': status != 'resulted' ? <Object>[] : [{'party': 'B', 'text': 'I would repeat it.'}],
    'note': 'No winner is declared beyond the pre-agreed criteria.'}};

const questions = [
  {'id': 'q1', 'type': 'single', 'text': 'Which day suits you?', 'required': true, 'options': ['Monday', 'Friday']},
  {'id': 'q2', 'type': 'multi', 'text': 'Which tools?', 'required': false, 'options': ['R', 'Python']},
  {'id': 'q3', 'type': 'scale', 'text': 'How useful?', 'required': true, 'min': 1, 'max': 5,
    'labels': ['Not at all', 'Very']},
  {'id': 'q4', 'type': 'number', 'text': 'How many hours?', 'required': true},
  {'id': 'q5', 'type': 'text', 'text': 'Anything else?', 'required': false},
  {'id': 'q6', 'type': 'attention', 'text': 'Pick blue', 'required': true, 'options': ['blue', 'red']},
];

Map<String, Object?> publicSurvey({String audience = 'agora'}) => {'id': 's1', 'audience': audience,
  'title': 'Lab meeting time', 'description': 'Help us choose.', 'by': 'An Agora research team', 'sponsored': false,
  'questions': questions, 'consent_text': 'Answers are used to pick a meeting time and nothing else.',
  'ethics': {'approved': true, 'board': 'Uni REB', 'protocol_id': 'P-12'}, 'raw_export': true, 'retention_days': 90,
  'closes_at': when, 'privacy': 'Answers are stored without your name or account.'};

Map<String, Object?> ownedSurvey({String status = 'draft', String audience = 'group'}) => {'id': 's1',
  'audience': audience, 'group_id': 'g1', 'title': 'Lab meeting time', 'description': 'Help us choose.',
  'status': status, 'questions': [questions.first], 'closes_at': status == 'draft' ? null : when};

const results = {'released': true, 'responses': 12, 'left_out': false, 'questions': [
  {'type': 'single', 'text': 'Which day suits you?', 'answered': 12, 'options': [
    {'option': 'Monday', 'count': 9}, {'option': 'Friday', 'count': null, 'label': 'fewer than 3'}]},
  {'type': 'number', 'text': 'How many hours?', 'answered': 12, 'mean': 2.5, 'median': 2, 'q1': 1, 'q3': 3},
  {'type': 'text', 'text': 'Anything else?', 'answered': 6, 'answers': ['Mornings please']}]};

Map<String, Object?> briefJson({bool raised = false}) => {'id': 'br1', 'category': 'consulting',
  'title': 'Soil sensor advice wanted', 'body': 'We need two hours with someone who calibrates soil sensors.',
  'compensation': 'Paid by the hour', 'remote': true, 'raised': raised, 'yours': false, 'matches_my_fields': true,
  'org': {'slug': 'terra', 'name': 'Terra Probe', 'kind': 'startup', 'verified': true}};

Map<String, Object?> orgJson({String? role}) => {'slug': 'terra', 'name': 'Terra Probe', 'kind': 'startup',
  'tagline': 'Sensors for real fields', 'about': 'We build probes.', 'website': 'https://terra.example.org',
  'location': 'Montreal', 'fields': ['Ecology'], 'stage': 'seed', 'looking_for': ['consulting'], 'verified': true,
  'open_briefs': [briefJson()], 'my_role': role, 'plan_label': 'Startup'};

const meJson = {'orgs': [{'seat_id': 'se1', 'role': 'member', 'accepted': false, 'slug': 'terra',
    'name': 'Terra Probe'}],
  'hands': [{'id': 'h1', 'brief_id': 'br1', 'brief': 'Soil sensor advice wanted', 'org': 'Terra Probe',
    'slug': 'terra', 'status': 'accepted', 'conversation_id': '77'}],
  'intros': [{'id': 'in1', 'org': 'Loam Labs', 'slug': 'loam', 'verified': true, 'category': 'hiring',
    'message': 'We liked your work on soil cores.', 'status': 'pending', 'open': true, 'conversation_id': null}],
  'optin': {'categories': <Object>[], 'paused': false, 'muted': [{'slug': 'mute-co', 'name': 'Mute Co'}]}};

/// Every read route the screens use; writes are added by the tests that make them.
FakeBackend social() {
  final fake = FakeBackend();
  void on(String path, Object? body) => fake.on('GET $path', body);
  on('/v1/features', {'modules': {for (final m in modules) m: 'labs'}});
  on('/v1/account/me', {'user_id': 'u1', 'age_checked': true, 'adult_confirmed': true});
  on('/v1/groups', [{'id': 'g1', 'name': 'Bayes club', 'my_role': 'admin'}]);
  on('/v1/groups/g1/members', [{'user_id': 'u1', 'display_name': 'Ada Byron'},
    {'user_id': 'u2', 'display_name': 'Bob Reyes'}, {'user_id': 'a1', 'display_name': 'Scribe', 'is_agent': true}]);
  on('/v1/requests/connections', [{'user_id': 'u5', 'display_name': 'Dana Kim', 'conversation_id': '7'}]);
  on('/v1/tickles', {'items': [tickleJson(), {...tickleJson(kind: 'worldbuilding'), 'id': 't2',
    'title': 'A city that migrates'}]});
  on('/v1/tickles/t1', tickleJson());
  on('/v1/tickles/t1/proposals', {'items': [proposalJson('p1'), proposalJson('p2', mine: true, myVote: 'yes'),
    proposalJson('p3', status: 'rejected')], 'next_offset': null});
  on('/v1/settleit/disputes', [disputeJson(turn: 'other'), {...disputeJson(), 'id': 'd2', 'topic': 'Which pipette?'}]);
  on('/v1/settleit/disputes/d1', disputeJson());
  on('/v1/settleit/disputes/d1/lab-candidates', [{'user_id': 'u7', 'display_name': 'Dana Kim', 'why': 'Same methods'}]);
  on('/v1/surveys/prefs', {'opted_in': true, 'show_sponsored': true});
  on('/v1/surveys/available', [{'id': 's1', 'title': 'Lab meeting time', 'audience': 'agora', 'by': 'A team',
    'questions': 6, 'sponsored': true, 'closes_at': when}]);
  on('/v1/surveys/answered', [{'id': 's1', 'title': 'Lab meeting time', 'audience': 'group', 'by': 'A team',
    'can_withdraw': true, 'closes_at': when}]);
  on('/v1/surveys/mine', [ownedSurvey(), {...ownedSurvey(status: 'closed', audience: 'agora'), 'id': 's2'}]);
  on('/v1/surveys/s1/take', publicSurvey());
  on('/v1/surveys/s1', ownedSurvey(status: 'live'));
  on('/v1/surveys/s1/results', results);
  on('/v1/surveys/s1/reaction', {'likes': 3, 'dislikes': 0, 'mine': 'like'});
  on('/v1/surveys/s1/comments', [{'id': 'cm1', 'author': 'Quiet Fern', 'mine': false, 'text': 'Fridays are hard.',
    'created_at': when}, {'id': 'cm2', 'author': 'Me', 'mine': true, 'text': 'Agreed.', 'created_at': when}]);
  on('/v1/business/directory', [{'slug': 'terra', 'name': 'Terra Probe', 'kind': 'startup',
    'tagline': 'Sensors for real fields', 'location': 'Montreal', 'fields': ['Ecology'], 'verified': true,
    'open_briefs': 1}]);
  on('/v1/business/briefs', [briefJson()]);
  on('/v1/business/me', meJson);
  on('/v1/business/orgs/terra', orgJson());
  return fake;
}

/// A server answer with a status and the server's own words.
http.Response refused(int status, String detail) => http.Response('{"detail":"$detail"}', status);

/// Pumps [child] as the app would, with the feature switches read.
Future<AgoraServices> show(WidgetTester tester, FakeBackend fake, Widget child, {double width = 360,
    double height = 5000, double textScale = 1, Brightness brightness = Brightness.dark,
    AgoraServices? services, bool settle = true}) async {
  tester.view.physicalSize = Size(width, height);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final s = services ?? fake.services();
  await s.launchFeatures.refresh();
  await tester.pumpWidget(AgoraScope(services: s, child: MaterialApp(debugShowCheckedModeBanner: false,
    theme: AgoraBrand.theme(brightness), home: child, builder: (context, w) => MediaQuery(
      data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(textScale)), child: w!))));
  if (settle) await tester.pumpAndSettle();
  return s;
}

/// Scrolls [finder] into view and taps it.
Future<void> tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Finder button(String label) => find.ancestor(of: find.text(label),
  matching: find.byWidgetPredicate((w) => w is ButtonStyleButton)).first;

Future<void> confirm(WidgetTester tester) => tap(tester, find.byKey(const Key('confirm-run')));
