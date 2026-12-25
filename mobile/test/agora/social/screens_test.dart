/// Feature off, loading, empty and refusals; accessibility and narrow large text for every screen.
library;

import 'dart:async';
import 'dart:convert';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/api/agora_client.dart';
import 'package:zulip/agora/api/agora_models.dart' show AgoraNotification;
import 'package:zulip/agora/api/json_http.dart';
import 'package:zulip/agora/api/mastodon.dart';
import 'package:zulip/agora/auth/token_provider.dart';
import 'package:zulip/agora/features/features_hub.dart';
import 'package:zulip/agora/features/launch_features.dart';
import 'package:zulip/agora/links.dart';
import 'package:zulip/agora/services.dart';
import 'package:zulip/agora/social/api/settleit_api.dart';
import 'package:zulip/agora/social/api/surveys_api.dart';
import 'package:zulip/agora/social/api/tickles_api.dart';
import 'package:zulip/agora/social/business_home.dart';
import 'package:zulip/agora/social/business_me.dart';
import 'package:zulip/agora/social/business_org.dart';
import 'package:zulip/agora/social/settle_detail.dart';
import 'package:zulip/agora/social/settle_list.dart';
import 'package:zulip/agora/social/settle_result.dart';
import 'package:zulip/agora/social/settle_runner.dart';
import 'package:zulip/agora/social/settle_test.dart';
import 'package:zulip/agora/social/survey_poll.dart';
import 'package:zulip/agora/social/survey_take.dart';
import 'package:zulip/agora/social/surveys_home.dart';
import 'package:zulip/agora/social/tickle_detail.dart';
import 'package:zulip/agora/social/tickle_proposals.dart';
import 'package:zulip/agora/social/tickle_reality.dart';
import 'package:zulip/agora/social/tickles_list.dart';

import '../fake_http.dart';
import 'fixtures.dart';

final _dispute = Dispute(disputeJson());

/// Every screen of the four modules, with something on it.
final screens = <String, Widget Function()>{
  'tickles': () => const TicklesScreen(),
  'new tickle': () => const NewTickleScreen(),
  'tickle': () => const TickleScreen(tickleId: 't1'),
  'propose': () => ProposeScreen(tickleId: 't1', fork: Tickle(tickleJson()).canon.first),
  'add evidence': () => const EvidenceScreen(tickleId: 't1'),
  'settle list': () => const SettleListScreen(),
  'new dispute': () => const NewDisputeScreen(),
  'dispute': () => const DisputeScreen(disputeId: 'd1'),
  'test form': () => TestFormScreen(dispute: _dispute),
  'result form': () => ResultFormScreen(dispute: Dispute(disputeJson(status: 'running'))),
  'runner search': () => const RunnerSearchScreen(disputeId: 'd1'),
  'surveys': () => const SurveysScreen(),
  'surveys, answered': () => const SurveysScreen(initialTab: 1),
  'surveys, mine': () => const SurveysScreen(initialTab: 2),
  'take survey': () => const TakeSurveyScreen(surveyId: 's1'),
  'manage poll': () => const ManageSurveyScreen(surveyId: 's1'),
  'new poll': () => const PollEditorScreen(),
  'edit poll': () => PollEditorScreen(draft: Survey(ownedSurvey())),
  'business directory': () => const BusinessScreen(),
  'business briefs': () => const BusinessScreen(initialTab: 1),
  'business mine': () => const BusinessScreen(initialTab: 2),
  'organisation': () => const OrgScreen(slug: 'terra'),
  'join team': () => const JoinTeamScreen(),
};

/// The read each screen starts with (null: it only writes).
const firstRead = <String, String?>{
  'tickles': '/v1/tickles', 'new tickle': '/v1/groups', 'tickle': '/v1/tickles/t1', 'settle list': '/v1/settleit/disputes',
  'new dispute': '/v1/requests/connections', 'dispute': '/v1/settleit/disputes/d1',
  'runner search': '/v1/settleit/disputes/d1/lab-candidates', 'surveys': '/v1/surveys/prefs',
  'surveys, answered': '/v1/surveys/answered', 'surveys, mine': '/v1/surveys/mine', 'take survey': '/v1/surveys/s1/take',
  'manage poll': '/v1/surveys/s1', 'new poll': '/v1/groups', 'edit poll': '/v1/groups',
  'business directory': '/v1/business/directory', 'business briefs': '/v1/business/briefs',
  'business mine': '/v1/business/me', 'organisation': '/v1/business/orgs/terra',
};

void main() {
  for (final MapEntry(key: name, value: build) in screens.entries) {
    testWidgets('feature off: $name shows nothing and asks nothing of the module', (tester) async {
      final fake = social()..on('GET /v1/features', {'modules': <String, Object?>{}});
      await show(tester, fake, build());
      expect(find.text("This isn't available yet."), findsOneWidget);
      check(fake.requests.where((r) => RegExp(r'/v1/(tickles|settleit|surveys|business)').hasMatch(r.url.path)))
        .isEmpty();
    });

    for (final b in Brightness.values) {
      testWidgets('${b.name}: $name is labelled, tappable and readable', (tester) async {
        final semantics = tester.ensureSemantics();
        await show(tester, social(), build(), brightness: b);
        expect(find.text('Try again'), findsNothing);
        await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
        await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
        await expectLater(tester, meetsGuideline(textContrastGuideline));
        semantics.dispose();
      });
    }

    testWidgets('320 wide at twice the text size: $name', (tester) async {
      // Overflow fails the test by itself; scroll so that everything is laid out on a phone-high screen.
      await show(tester, social(), build(), width: 320, height: 640, textScale: 2);
      for (var i = 0; i < 25 && find.byType(SingleChildScrollView).evaluate().isNotEmpty; i++) {
        await tester.drag(find.byType(SingleChildScrollView).first, const Offset(0, -500), warnIfMissed: false);
        await tester.pumpAndSettle();
      }
    });
  }

  for (final MapEntry(key: name, value: path) in firstRead.entries) {
    for (final (status, detail, shown) in const [
      (403, 'you cannot do this', 'You cannot do this.'),
      (404, 'not found here', 'Not found here.'),
      (500, 'boom', 'Agora had a problem on its side. Try again in a moment.'),
    ]) {
      testWidgets('$status: $name says why and offers another try', (tester) async {
        final fake = social()..on('GET $path', refused(status, detail));
        await show(tester, fake, screens[name]!());
        expect(find.text(shown), findsOneWidget);
        expect(find.text('Try again'), findsOneWidget);
      });
    }
  }

  testWidgets('every screen with a first read shows a spinner while waiting', (tester) async {
    for (final name in firstRead.keys) {
      final hold = Completer<void>();
      final client = MockClient((r) async {
        if (r.url.path != '/v1/features') await hold.future;
        return http.Response(jsonEncode(r.url.path == '/v1/features' ? {'modules': {for (final m in modules) m: 'ga'}}
          : <String, Object?>{}), 200);
      });
      final tokens = DevTokenProvider('dev:a');
      final s = AgoraServices(tokens: tokens,
        agora: AgoraClient(JsonHttp(baseUrl: Uri.parse('http://api.test'), tokens: tokens, client: client)),
        mastodon: MastodonClient(JsonHttp(baseUrl: Uri.parse('http://social.test'), tokens: tokens, client: client)));
      await tester.pumpWidget(const SizedBox());
      await show(tester, FakeBackend(), screens[name]!(), services: s, settle: false);
      await tester.pump(const Duration(milliseconds: 50));
      check(find.byType(CircularProgressIndicator).evaluate(), because: name).isNotEmpty();
      await tester.pumpWidget(const SizedBox());
      hold.complete();
      await tester.pumpAndSettle();
    }
  });

  testWidgets('empty lists say so', (tester) async {
    Future<void> empty(String path, Object? body, Widget screen, String words) async {
      final fake = social()..on('GET $path', body);
      await tester.pumpWidget(const SizedBox());
      await show(tester, fake, screen);
      expect(find.textContaining(words), findsOneWidget, reason: path);
    }
    await empty('/v1/tickles', {'items': <Object>[]}, const TicklesScreen(), 'No tickles yet.');
    await empty('/v1/groups', <Object>[], const NewTickleScreen(), 'belongs to a group');
    await empty('/v1/settleit/disputes', <Object>[], const SettleListScreen(), 'Nothing to settle yet.');
    await empty('/v1/settleit/disputes/d1/lab-candidates', <Object>[], const RunnerSearchScreen(disputeId: 'd1'),
      'Nobody independent was found');
    await empty('/v1/surveys/available', <Object>[], const SurveysScreen(), 'No surveys for you right now.');
    await empty('/v1/surveys/answered', <Object>[], const SurveysScreen(initialTab: 1), 'not answered any surveys');
    await empty('/v1/surveys/mine', <Object>[], const SurveysScreen(initialTab: 2), 'not made a poll yet');
    await empty('/v1/business/directory', <Object>[], const BusinessScreen(), 'No organisations match.');
    await empty('/v1/business/briefs', <Object>[], const BusinessScreen(initialTab: 1), 'No open briefs right now.');
    await empty('/v1/business/me', <String, Object?>{}, const BusinessScreen(initialTab: 2), 'No intro requests.');
  });

  testWidgets('Tools lists only the modules the server lists', (tester) async {
    await show(tester, social()..on('GET /v1/features', {'modules': {'surveys': 'beta'}}), const FeaturesHub());
    expect(find.text('Surveys & polls'), findsOneWidget);
    for (final t in ['Tickles', 'Settle It', 'Startups & business']) {
      expect(find.text(t), findsNothing);
    }
    check(Feature.tools.containsAll(modules)).isTrue();
  });

  testWidgets('each Tools tile opens its screen', (tester) async {
    for (final (tile, type) in const [('Tickles', TicklesScreen), ('Settle It', SettleListScreen),
        ('Surveys & polls', SurveysScreen), ('Startups & business', BusinessScreen)]) {
      await tester.pumpWidget(const SizedBox());
      await show(tester, social(), const FeaturesHub());
      await tap(tester, find.text(tile));
      expect(find.byType(type), findsOneWidget);
    }
  });

  testWidgets('notifications open the right screen', (tester) async {
    for (final (kind, data, type) in const <(String, Map<String, Object?>, Type)>[
      ('tickles.proposal_accepted', {'tickle_id': 't1'}, TickleScreen),
      ('tickles.removed', {}, TicklesScreen),
      ('settleit.sealed', {'dispute_id': 'd1'}, DisputeScreen),
      ('surveys.group_poll', {'survey_id': 's1', 'group_id': 'g1'}, TakeSurveyScreen),
      ('surveys.closed', {'survey_id': 's1'}, ManageSurveyScreen),
      ('business.intro', {'intro_id': 'in1', 'org': 'terra'}, BusinessScreen),
      ('business.seat_invite', {'seat_id': 'se1', 'org': 'terra'}, BusinessScreen),
      ('business.hand_declined', {'interest_id': 'h1'}, BusinessScreen),
      ('business.hand_received', {'org': 'terra', 'brief_id': 'br1'}, OrgScreen),
      ('business.plan_ended', {'org': 'terra'}, OrgScreen),
    ]) {
      final link = linkFor(AgoraNotification.fromJson({'id': 'n', 'kind': kind, 'title': 't', 'data': data}));
      await tester.pumpWidget(const SizedBox());
      await show(tester, social(), link!.screen!());
      expect(find.byType(type), findsOneWidget, reason: kind);
    }
  });
}
