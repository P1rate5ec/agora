/// Each module's steps, tapped through, with the exact requests they send.
library;

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/social/business_home.dart';
import 'package:zulip/agora/social/business_me.dart';
import 'package:zulip/agora/social/settle_detail.dart';
import 'package:zulip/agora/social/settle_list.dart';
import 'package:zulip/agora/social/survey_poll.dart';
import 'package:zulip/agora/social/survey_take.dart';
import 'package:zulip/agora/social/surveys_home.dart';
import 'package:zulip/agora/social/tickle_detail.dart';

import '../fake_http.dart';
import 'fixtures.dart';

/// Lets a write succeed.
void ok(FakeBackend fake, String call, [Object? body = const <String, Object?>{}]) => fake.on(call, body);

int sent(FakeBackend fake, String call) => fake.requests.where((r) => '${r.method} ${r.url.path}' == call).length;

Future<void> type(WidgetTester tester, Finder finder, String text) async {
  await tester.ensureVisible(finder);
  await tester.enterText(finder, text);
  await tester.pumpAndSettle();
}

void main() {
  group('tickles', () {
    const vote = 'POST /v1/tickles/proposals/p1/vote';

    testWidgets('canon, branches, earlier wording, removed entries', (tester) async {
      await show(tester, social(), const TickleScreen(tickleId: 't1'));
      expect(find.text('1. They speak once a century.'), findsOneWidget);
      expect(find.text('Branch: Loud ice'), findsOneWidget);
      expect(find.text('Forks after entry 1.'), findsOneWidget);
      expect(find.text('3. This entry was removed.'), findsOneWidget);
      expect(find.textContaining('Written by an AI agent'), findsOneWidget);
      await tap(tester, find.text('Earlier wording (1)'));
      expect(find.text('Version 1: They hum.'), findsOneWidget);
    });

    testWidgets('vote, then clear it', (tester) async {
      final fake = social();
      ok(fake, vote);
      await show(tester, fake, const TickleScreen(tickleId: 't1'));
      await tap(tester, find.byKey(const Key('vote-yes-p1')));
      check(fake.lastBody(vote)).deepEquals({'vote': 'yes'});
      ok(fake, 'POST /v1/tickles/proposals/p2/vote');
      await tap(tester, find.byKey(const Key('vote-yes-p2'))); // already my vote
      check(fake.lastBody('POST /v1/tickles/proposals/p2/vote')).deepEquals({'vote': 'clear'});
    });

    testWidgets('a refused vote says why and reloads', (tester) async {
      final fake = social()..on(vote, refused(409, 'voting on this proposal is closed'));
      await show(tester, fake, const TickleScreen(tickleId: 't1'));
      await tap(tester, find.byKey(const Key('vote-no-p1')));
      expect(find.textContaining('Voting on this proposal is closed.'), findsOneWidget);
      check(sent(fake, 'GET /v1/tickles/t1')).equals(2);
    });

    testWidgets('propose a fork with a name; edit and withdraw my own', (tester) async {
      final fake = social();
      ok(fake, 'POST /v1/tickles/t1/proposals');
      ok(fake, 'PUT /v1/tickles/proposals/p2');
      ok(fake, 'POST /v1/tickles/proposals/p2/withdraw');
      await show(tester, fake, const TickleScreen(tickleId: 't1'));
      await tap(tester, find.bySemanticsLabel('Fork after entry 1'));
      await type(tester, find.byType(TextField).first, 'Quiet ice');
      await type(tester, find.byKey(const Key('proposal-text')), 'They write instead.');
      await tap(tester, button('Send proposal'));
      check(fake.lastBody('POST /v1/tickles/t1/proposals')).deepEquals(
        {'text': 'They write instead.', 'parent_canon_id': 'c1', 'branch_name': 'Quiet ice'});

      await tap(tester, button('Edit'));
      expect(find.textContaining('Editing clears the votes'), findsOneWidget);
      await type(tester, find.byKey(const Key('ask-text')), 'They answer in meltwater.');
      await tap(tester, find.byKey(const Key('ask-send')));
      check(fake.lastBody('PUT /v1/tickles/proposals/p2')).deepEquals({'text': 'They answer in meltwater.'});

      await tap(tester, button('Withdraw'));
      check(sent(fake, 'POST /v1/tickles/proposals/p2/withdraw')).equals(0); // asks first
      await confirm(tester);
      check(sent(fake, 'POST /v1/tickles/proposals/p2/withdraw')).equals(1);
    });

    testWidgets('rate, weigh a link, report an entry', (tester) async {
      final fake = social();
      ok(fake, 'POST /v1/tickles/t1/reality');
      ok(fake, 'POST /v1/tickles/evidence/e1/verdict');
      ok(fake, 'POST /v1/tickles/report', {'report_id': 'r'});
      await show(tester, fake, const TickleScreen(tickleId: 't1'));
      expect(find.textContaining('30 out of 100'), findsOneWidget);
      await tap(tester, button('Save rating'));
      check(fake.lastBody('POST /v1/tickles/t1/reality')).deepEquals({'score': 40});
      await tap(tester, find.bySemanticsLabel('Weak: Ice acoustics'));
      check(fake.lastBody('POST /v1/tickles/evidence/e1/verdict')).deepEquals({'verdict': 'weak'});
      await tap(tester, find.bySemanticsLabel('Report entry 1'));
      await tap(tester, find.byKey(const Key('report-send')));
      check(fake.lastBody('POST /v1/tickles/report'))
        .deepEquals({'target': 'canon', 'target_id': 'c1', 'reason': 'other', 'details': ''});
    });

    testWidgets('an archived tickle offers no changes', (tester) async {
      final fake = social()..on('GET /v1/tickles/t1', tickleJson(archived: true));
      await show(tester, fake, const TickleScreen(tickleId: 't1'));
      expect(find.text('Propose'), findsNothing);
      expect(find.text('Add a link'), findsNothing);
      expect(find.textContaining('archived'), findsOneWidget);
    });
  });

  group('settle it', () {
    const d = '/v1/settleit/disputes/d1';

    testWidgets('what waits for me comes first, with whose turn it is', (tester) async {
      await show(tester, social(), const SettleListScreen());
      expect(find.text('Your turn'), findsOneWidget);
      expect(find.text('Waiting for Bob Reyes'), findsOneWidget);
      check(tester.getTopLeft(find.text('Which pipette?')).dy)
        .isLessThan(tester.getTopLeft(find.textContaining('higher temperature')).dy);
    });

    testWidgets('start with a person chosen by name', (tester) async {
      final fake = social();
      ok(fake, 'POST /v1/settleit/disputes', disputeJson(status: 'invited', actions: const ['withdraw']));
      await show(tester, fake, const NewDisputeScreen());
      await tap(tester, find.byType(DropdownButtonFormField<String>));
      expect(find.text('Scribe'), findsNothing); // agents are not offered, nor is the member
      expect(find.text('Ada Byron'), findsNothing);
      await tap(tester, find.text('Dana Kim').last);
      await type(tester, find.byKey(const Key('dispute-topic')), 'Does it?');
      await tap(tester, button('Send invitation'));
      check(fake.lastBody('POST /v1/settleit/disputes')).deepEquals({'other_user_id': 'u5', 'topic': 'Does it?'});
    });

    testWidgets('accept an invitation', (tester) async {
      final fake = social()..on('GET $d', disputeJson(status: 'invited', actions: const ['accept', 'decline']));
      ok(fake, 'POST $d/respond');
      await show(tester, fake, const DisputeScreen(disputeId: 'd1'));
      await tap(tester, button('Accept'));
      check(fake.lastBody('POST $d/respond')).deepEquals({'accept': true});
    });

    testWidgets('a hidden claim shows nothing; mine is submitted', (tester) async {
      final fake = social()..on('GET $d', disputeJson(otherHidden: true, actions: const ['write_claim']));
      ok(fake, 'PUT $d/claim');
      await show(tester, fake, const DisputeScreen(disputeId: 'd1'));
      expect(find.text('It does not.'), findsNothing);
      expect(find.textContaining('You will see it once you submit yours'), findsOneWidget);
      await type(tester, find.byKey(const Key('claim-claim')), 'It does, a lot.');
      await tap(tester, button('Save changes'));
      check(fake.lastBody('PUT $d/claim'))
        .deepEquals({'claim': 'It does, a lot.', 'prediction': '5% more', 'would_change_mind': 'No difference'});
    });

    testWidgets('sign exactly the version read, after being told it seals', (tester) async {
      final fake = social();
      ok(fake, 'POST $d/sign');
      await show(tester, fake, const DisputeScreen(disputeId: 'd1'));
      await tap(tester, button('Sign version 2'));
      expect(find.textContaining('seals this test'), findsOneWidget);
      check(sent(fake, 'POST $d/sign')).equals(0);
      await confirm(tester);
      check(fake.lastBody('POST $d/sign')).deepEquals({'version': 2});
    });

    testWidgets('propose a test with plain outcome boxes', (tester) async {
      final fake = social()..on('GET $d', disputeJson(actions: const ['write_claim', 'propose_test']));
      ok(fake, 'POST $d/tests');
      await show(tester, fake, const DisputeScreen(disputeId: 'd1'));
      await tap(tester, button('Suggest changes'));
      await tap(tester, button('Add another possible result'));
      await type(tester, find.bySemanticsLabel('Another possible result 1'), 'No yield at all');
      await tap(tester, button('Send new version'));
      check(fake.lastBody('POST $d/tests')).deepEquals({'protocol': 'Ten runs at each temperature.',
        'success_criteria': {'supports_a': 'Rise above 3%', 'supports_b': 'Rise below 1%',
          'other_1': 'No yield at all'},
        'inconclusive_criteria': 'Between'});
    });

    testWidgets('choose who runs it: me, or someone independent', (tester) async {
      final fake = social()..on('GET $d', disputeJson(status: 'sealed', actions: const ['choose_runner']));
      ok(fake, 'POST $d/lab');
      await show(tester, fake, const DisputeScreen(disputeId: 'd1'));
      await tap(tester, button('I will run it'));
      check(fake.lastBody('POST $d/lab')).deepEquals({'lab_user_id': 'u1'});
      await tap(tester, button('Someone independent'));
      await tap(tester, find.text('Dana Kim'));
      await confirm(tester);
      check(fake.lastBody('POST $d/lab')).deepEquals({'lab_user_id': 'u7'});
    });

    testWidgets('a paid run is answered on the website: no amount, no agreeing here', (tester) async {
      final fake = social()..on('GET $d', disputeJson(status: 'lab_pending', you: 'runner', fee: true,
        runner: 'third', actions: const ['accept_run', 'decline_run']));
      await show(tester, fake, const DisputeScreen(disputeId: 'd1'));
      expect(find.textContaining('arranged on the Agora website'), findsOneWidget);
      expect(find.textContaining('50'), findsNothing);
      expect(find.text('I will run it'), findsNothing);
      expect(find.text('Decline'), findsOneWidget);
    });

    testWidgets('record a result with a plain outcome', (tester) async {
      final fake = social()..on('GET $d', disputeJson(status: 'running', actions: const ['submit_result']));
      ok(fake, 'POST $d/result');
      await show(tester, fake, const DisputeScreen(disputeId: 'd1'));
      await tap(tester, button('Record the result'));
      await tap(tester, find.text('Supports you'));
      await type(tester, find.byKey(const Key('result-notes')), 'Yield rose 4%.');
      await tap(tester, button('Record result'));
      await confirm(tester);
      check(fake.lastBody('POST $d/result'))
        .deepEquals({'outcome': 'supports_a', 'observations': 'Yield rose 4%.', 'evidence_url': ''});
    });

    testWidgets('acknowledge or contest; a contest needs a reason', (tester) async {
      final fake = social()..on('GET $d',
        disputeJson(status: 'resulted', actions: const ['acknowledge', 'contest', 'respond']));
      ok(fake, 'POST $d/result/answer');
      await show(tester, fake, const DisputeScreen(disputeId: 'd1'));
      expect(find.text('Bob Reyes contested it: Only nine runs.'), findsOneWidget);
      await tap(tester, button('Contest it'));
      check(tester.widget<FilledButton>(find.byKey(const Key('ask-send'))).onPressed).isNull();
      await type(tester, find.byKey(const Key('ask-text')), 'Bad balance');
      await tap(tester, find.byKey(const Key('ask-send')));
      check(fake.lastBody('POST $d/result/answer')).deepEquals({'verdict': 'contested', 'reason': 'Bad balance'});
      await tap(tester, button('Acknowledge the result'));
      check(fake.lastBody('POST $d/result/answer')).deepEquals({'verdict': 'acknowledged', 'reason': ''});
    });

    testWidgets('withdraw asks first', (tester) async {
      final fake = social();
      ok(fake, 'POST $d/withdraw');
      await show(tester, fake, const DisputeScreen(disputeId: 'd1'));
      await tap(tester, button('Withdraw'));
      check(sent(fake, 'POST $d/withdraw')).equals(0);
      await confirm(tester);
      check(sent(fake, 'POST $d/withdraw')).equals(1);
    });
  });

  group('surveys', () {
    testWidgets('required questions are checked, then every type is sent', (tester) async {
      final fake = social();
      ok(fake, 'POST /v1/surveys/s1/answers');
      await show(tester, fake, const TakeSurveyScreen(surveyId: 's1'));
      check(tester.widget<FilledButton>(find.ancestor(of: find.text('Send answers'),
        matching: find.byType(FilledButton))).onPressed).isNull(); // no consent yet
      await tap(tester, find.byKey(const Key('survey-consent')));
      await tap(tester, button('Send answers'));
      expect(find.textContaining('Please answer: Which day suits you?; How useful?; How many hours?; Pick blue'),
        findsOneWidget);
      check(sent(fake, 'POST /v1/surveys/s1/answers')).equals(0);
      await tap(tester, find.text('Friday'));
      await tap(tester, find.text('Python'));
      await tap(tester, find.text('4'));
      await type(tester, find.byKey(const Key('answer-q4')), 'many');
      await tap(tester, button('Send answers'));
      expect(find.text('"How many hours?" needs a number.'), findsOneWidget);
      await type(tester, find.byKey(const Key('answer-q4')), '2,5');
      await type(tester, find.byKey(const Key('answer-q5')), 'No.');
      await tap(tester, find.text('blue'));
      await tap(tester, button('Send answers'));
      check(fake.lastBody('POST /v1/surveys/s1/answers')).deepEquals({'consent': true, 'answers':
        {'q1': 'Friday', 'q2': ['Python'], 'q3': 4, 'q4': 2.5, 'q5': 'No.', 'q6': 'blue'}});
      expect(find.text('Thank you. Your answers were recorded anonymously.'), findsOneWidget);
    });

    testWidgets('already answered: can withdraw and talk', (tester) async {
      final fake = social()..on('GET /v1/surveys/s1/take', refused(409, 'you already answered this survey'));
      ok(fake, 'DELETE /v1/surveys/s1/answers/mine');
      await show(tester, fake, const TakeSurveyScreen(surveyId: 's1'));
      expect(find.text('You already answered this survey.'), findsOneWidget);
      expect(find.text('Fridays are hard.'), findsOneWidget);
      await tap(tester, button('Withdraw my answers'));
      await confirm(tester);
      expect(find.text('Your answers were withdrawn and deleted.'), findsOneWidget);
    });

    testWidgets('like, comment, delete mine, report another', (tester) async {
      final fake = social()..on('GET /v1/surveys/s1/take', refused(409, 'x'));
      ok(fake, 'POST /v1/surveys/s1/reaction', {'likes': 2, 'dislikes': 0, 'mine': 'none'});
      ok(fake, 'POST /v1/surveys/s1/comments');
      ok(fake, 'DELETE /v1/surveys/comments/cm2');
      ok(fake, 'POST /v1/surveys/comments/cm1/report');
      await show(tester, fake, const TakeSurveyScreen(surveyId: 's1'));
      await tap(tester, button('Like (3)'));
      check(fake.lastBody('POST /v1/surveys/s1/reaction')).deepEquals({'value': 'none'}); // tapped again
      expect(find.text('Like (2)'), findsOneWidget);
      await type(tester, find.byKey(const Key('survey-comment')), 'Hello');
      await tap(tester, button('Post comment'));
      check(fake.lastBody('POST /v1/surveys/s1/comments')).deepEquals({'text': 'Hello'});
      await tap(tester, button('Delete comment'));
      await confirm(tester);
      check(sent(fake, 'DELETE /v1/surveys/comments/cm2')).equals(1);
      await tap(tester, find.bySemanticsLabel('Report the comment by Quiet Fern'));
      await type(tester, find.byKey(const Key('ask-text')), 'rude');
      await tap(tester, find.byKey(const Key('ask-send')));
      check(fake.lastBody('POST /v1/surveys/comments/cm1/report')).deepEquals({'reason': 'rude'});
    });

    testWidgets('opt in is off until turned on', (tester) async {
      final fake = social()..on('GET /v1/surveys/prefs', {'opted_in': false, 'show_sponsored': true});
      ok(fake, 'PUT /v1/surveys/prefs', {'opted_in': true});
      await show(tester, fake, const SurveysScreen());
      check(tester.widget<SwitchListTile>(find.byKey(const Key('survey-opt-in'))).value).isFalse();
      await tap(tester, find.byKey(const Key('survey-opt-in')));
      check(fake.lastBody('PUT /v1/surveys/prefs')).deepEquals({'opted_in': true});
    });

    testWidgets('write a group poll and publish it', (tester) async {
      final fake = social()..on('GET /v1/surveys/s1', ownedSurvey());
      ok(fake, 'POST /v1/surveys', ownedSurvey());
      ok(fake, 'POST /v1/surveys/s1/publish', {'status': 'live'});
      await show(tester, fake, const PollEditorScreen());
      await type(tester, find.byKey(const Key('poll-title')), 'Lunch?');
      await type(tester, find.byKey(const Key('question-0')), 'Where?');
      await type(tester, find.byKey(const Key('options-0')), 'Here\n\nThere\n');
      await tap(tester, button('Save draft'));
      check(fake.lastBody('POST /v1/surveys')).deepEquals({'audience': 'group', 'group_id': 'g1',
        'title': 'Lunch?', 'description': '',
        'questions': [{'type': 'single', 'text': 'Where?', 'required': true, 'options': ['Here', 'There']}]});
      await tap(tester, button('Publish'));
      await confirm(tester);
      check(sent(fake, 'POST /v1/surveys/s1/publish')).equals(1);
    });

    testWidgets('results are bars a screen reader can say; close', (tester) async {
      final semantics = tester.ensureSemantics();
      final fake = social();
      ok(fake, 'POST /v1/surveys/s1/close');
      await show(tester, fake, const ManageSurveyScreen(surveyId: 's1'));
      expect(find.bySemanticsLabel('Monday: 9 of 12, 75 percent'), findsOneWidget);
      expect(find.bySemanticsLabel('Friday: fewer than 3'), findsOneWidget);
      expect(find.text('Mornings please'), findsOneWidget);
      await tap(tester, button('Close'));
      await confirm(tester);
      check(sent(fake, 'POST /v1/surveys/s1/close')).equals(1);
      semantics.dispose();
    });

    testWidgets('an Agora-wide draft cannot be published or paid from the phone', (tester) async {
      final fake = social()..on('GET /v1/surveys/s1', ownedSurvey(audience: 'agora'));
      await show(tester, fake, const ManageSurveyScreen(surveyId: 's1'));
      expect(find.text(surveysOnTheWeb), findsOneWidget);
      for (final word in ['Publish', 'Edit', 'Delete', 'Close', 'Pay', 'Buy', 'CAD', r'$', 'http']) {
        expect(find.textContaining(word), findsNothing, reason: word);
      }
    });
  });

  group('business', () {
    testWidgets('raise a hand with a note', (tester) async {
      final fake = social();
      ok(fake, 'POST /v1/business/briefs/br1/hands', {'id': 'h'});
      await show(tester, fake, const BusinessScreen(initialTab: 1));
      await tap(tester, find.bySemanticsLabel('Interested in Soil sensor advice wanted'));
      expect(find.textContaining('not your name'), findsOneWidget);
      await type(tester, find.byKey(const Key('ask-text')), 'I calibrate probes.');
      await tap(tester, find.byKey(const Key('ask-send')));
      check(fake.lastBody('POST /v1/business/briefs/br1/hands')).deepEquals({'note': 'I calibrate probes.'});
      expect(find.textContaining('You raised your hand'), findsOneWidget);
    });

    testWidgets('intros: accept after a warning, decline, mute, stop all, withdraw a hand', (tester) async {
      final fake = social();
      for (final call in ['POST /v1/business/intros/in1/answer', 'POST /v1/business/me/muted',
          'POST /v1/business/me/stop-all', 'DELETE /v1/business/hands/h1', 'POST /v1/business/seats/se1/answer']) {
        ok(fake, call);
      }
      await show(tester, fake, const BusinessScreen(initialTab: 2));
      await tap(tester, find.bySemanticsLabel('Accept the intro from Loam Labs'));
      expect(find.textContaining('see your name'), findsOneWidget);
      await confirm(tester);
      check(fake.lastBody('POST /v1/business/intros/in1/answer')).deepEquals({'accept': true});
      await tap(tester, find.bySemanticsLabel('Decline the intro from Loam Labs'));
      await confirm(tester);
      check(fake.lastBody('POST /v1/business/intros/in1/answer')).deepEquals({'accept': false});
      await tap(tester, button('Mute Loam Labs'));
      await confirm(tester);
      check(fake.lastBody('POST /v1/business/me/muted')).deepEquals({'slug': 'loam', 'muted': true});
      await tap(tester, button('Stop all business intros'));
      await confirm(tester);
      check(sent(fake, 'POST /v1/business/me/stop-all')).equals(1);
      await tap(tester, find.bySemanticsLabel('Withdraw your hand on Soil sensor advice wanted'));
      await confirm(tester);
      check(sent(fake, 'DELETE /v1/business/hands/h1')).equals(1);
      await tap(tester, button('Accept seat'));
      await confirm(tester);
      check(fake.lastBody('POST /v1/business/seats/se1/answer')).deepEquals({'accept': true});
    });

    testWidgets('category opt-ins are off by default and saved as ticked', (tester) async {
      final fake = social();
      ok(fake, 'PUT /v1/business/me/optin');
      await show(tester, fake, const BusinessScreen(initialTab: 2));
      for (final box in tester.widgetList<CheckboxListTile>(find.byType(CheckboxListTile))) {
        check(box.value).equals(false);
      }
      await tap(tester, find.byKey(const Key('optin-pilot')));
      await tap(tester, button('Save'));
      check(fake.lastBody('PUT /v1/business/me/optin')).deepEquals({'categories': ['pilot'], 'paused': false});
    });

    testWidgets('join a team from a pasted invite link', (tester) async {
      final fake = social();
      ok(fake, 'POST /v1/business/invites/peek', {'org': 'Terra Probe', 'role': 'member'});
      ok(fake, 'POST /v1/business/invites/redeem', {'slug': 'terra'});
      await show(tester, fake, const JoinTeamScreen());
      await type(tester, find.byKey(const Key('join-code')), 'https://app.example/business/join#abcdefghijkl ');
      await tap(tester, button('Check the invite'));
      check(fake.lastBody('POST /v1/business/invites/peek')).deepEquals({'code': 'abcdefghijkl'});
      await tap(tester, button('Join the team'));
      expect(find.text('We build probes.'), findsOneWidget);
    });

    testWidgets('search the directory; no prices anywhere', (tester) async {
      final fake = social();
      await show(tester, fake, const BusinessScreen());
      await type(tester, find.byType(TextField), 'soil');
      await tap(tester, find.byTooltip('Search'));
      check(fake.last('GET /v1/business/directory').url.queryParameters['q']).equals('soil');
      await tap(tester, find.text('Terra Probe'));
      for (final word in ['CAD', r'$', 'price', 'Upgrade', 'Buy']) {
        expect(find.textContaining(word), findsNothing, reason: word);
      }
    });
  });
}
