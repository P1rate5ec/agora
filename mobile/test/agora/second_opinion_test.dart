import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/features/second_opinion.dart';
import 'package:zulip/agora/features/second_opinion_detail.dart';
import 'package:zulip/agora/features/second_opinion_api.dart';

import 'everything.dart';
import 'everything_tools.dart';
import 'fake_http.dart';
import 'screen_helpers.dart';

const _v = '/v1/secondopinion';

void main() {
  late FakeBackend fake;

  Future<void> open(WidgetTester tester, Widget w) async {
    usePhone(tester);
    await tester.pumpWidget(screen(fake.services(), w));
    await tester.pumpAndSettle();
  }

  setUp(() => fake = everything());

  testWidgets('ask: free, and nothing about a price is sent', (tester) async {
    fake.on('POST $_v/escalations', opinionJson('o1', 'requester', 'team', ['cancel']));
    await open(tester, const SecondOpinionScreen());
    expect(find.text('Answer ready'), findsOneWidget);
    await tester.tap(find.text('Ask'));
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'Your question'), 'Is this right?');
    await tapShown(tester, find.text('No rush (experts have a day)').hitTestable());
    await tester.tap(find.text('Within 4 hours').last);
    await tester.pumpAndSettle();
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_v/escalations')).deepEquals({'question': 'Is this right?', 'context_kind': 'other',
      'deadline_minutes': 240, 'confidential': true});
    expect(find.byType(OpinionScreen), findsOneWidget);
  });

  testWidgets('asked from a group, it goes to that group', (tester) async {
    fake.on('POST $_v/escalations', opinionJson('o1', 'requester', 'team', ['cancel']));
    await open(tester, const AskOpinionScreen(contextKind: 'group', groupId: 'g1'));
    expect(find.text('Ask teammates from'), findsNothing);
    await tester.enterText(find.widgetWithText(TextField, 'Your question'), 'Q');
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_v/escalations')).deepEquals({'question': 'Q', 'context_kind': 'group', 'group_id': 'g1',
      'confidential': true});
  });

  testWidgets('the one who asked accepts, refuses with a reason, and thanks', (tester) async {
    fake
      ..on('POST $_v/escalations/o1/accept', {'id': 'o1'})
      ..on('POST $_v/escalations/o1/helpful', {'ok': true});
    await open(tester, const OpinionScreen(opinionId: 'o1'));
    expect(find.text('It is, for one test.'), findsOneWidget);
    expect(find.textContaining('not professional, medical or legal advice'), findsOneWidget);
    await tapShown(tester, find.text('Accept'));
    check(fake.lastBody('POST $_v/escalations/o1/accept')).deepEquals({'accepted': true, 'reason': ''});
    await tapShown(tester, find.text('Refuse'));
    await tester.enterText(find.byKey(const Key('write-text')), 'Wrong test');
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_v/escalations/o1/accept')).deepEquals({'accepted': false, 'reason': 'Wrong test'});
    await tapShown(tester, find.text('Yes, it helped'));
    check(fake.lastBody('POST $_v/escalations/o1/helpful')).deepEquals({'helpful': true, 'show_name': false});
    await tapShown(tester, find.text('Thank them with my name'));
    await tapShown(tester, find.text('Yes, it helped'));
    check(fake.lastBody('POST $_v/escalations/o1/helpful')).deepEquals({'helpful': true, 'show_name': true});
  });

  test('a cancelled question still has words', () {
    final o = Opinion.fromJson({'id': 'x', 'role': 'helper', 'state': 'cancelled', 'question': null,
      'closed_note': 'The person who asked cancelled this question.'});
    check(o.question).equals('A question that was cancelled');
    check(o.closedNote).equals('The person who asked cancelled this question.');
  });

  testWidgets('a confidential question is taken only after a promise; a lost race is said and reloaded', (tester) async {
    fake.routes['POST $_v/escalations/o2/claim'] = (_) =>
      http.Response('{"detail":"someone else took it"}', 409, headers: {'content-type': 'application/json'});
    await open(tester, const OpinionScreen(opinionId: 'o2'));
    expect(find.text('A question about statistics'), findsOneWidget);
    await tapShown(tester, find.text("I'll answer"));
    check(count(fake, 'POST $_v/escalations/o2/claim')).equals(0);
    await tapShown(tester, find.text('I will keep what I read confidential'));
    await tapShown(tester, find.text("I'll answer"));
    check(fake.lastBody('POST $_v/escalations/o2/claim')).deepEquals({'agree_confidentiality': true});
    expect(find.text('Someone else took it.'), findsOneWidget);
    check(count(fake, 'GET $_v/escalations/o2')).equals(2);
  });

  testWidgets('answer with how sure and the sources; give it back; report', (tester) async {
    fake
      ..on('POST $_v/escalations/o3/answer', {'id': 'o3'})
      ..on('POST $_v/escalations/o3/release', {'released': true})
      ..on('POST $_v/escalations/o3/report', {'report_id': 'r'});
    await open(tester, const OpinionScreen(opinionId: 'o3'));
    await tapShown(tester, find.text('Write your answer'));
    await tester.enterText(find.widgetWithText(TextField, 'Your answer'), 'Yes.');
    await tapShown(tester, find.text('Prefer not to say').hitTestable());
    await tester.tap(find.text('Fairly sure').last);
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'Sources (optional, one per line)'), 'Doe 2020\n\nRoe 2021 ');
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_v/escalations/o3/answer'))
      .deepEquals({'text': 'Yes.', 'confidence': 0.7, 'references': ['Doe 2020', 'Roe 2021']});
    await tapShown(tester, find.text('Give it back'));
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    check(count(fake, 'POST $_v/escalations/o3/release')).equals(1);
    await tapShown(tester, find.text('Report'));
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_v/escalations/o3/report')).deepEquals({'reason': 'spam', 'details': ''});
  });

  testWidgets('nobody took it: says why and lets me ask again with the same words', (tester) async {
    await open(tester, const OpinionScreen(opinionId: 'o4'));
    expect(find.text('No one took it in time.'), findsOneWidget);
    await tapShown(tester, find.text('Ask again'));
    expect(find.widgetWithText(TextField, 'Is this p-value right?'), findsOneWidget);
  });

  testWidgets('expert profile: opt in, then leave', (tester) async {
    fake.routes['GET $_v/expert'] = (_) => http.Response('{"detail":"not an expert"}', 404);
    fake
      ..on('PUT $_v/expert', expertJson)
      ..on('DELETE $_v/expert', {'left': true});
    await open(tester, const SecondOpinionScreen(initialTab: 2));
    await tester.tap(find.text('Set up'));
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'Your fields'), 'CRISPR, imaging');
    fake.on('GET $_v/expert', expertJson);
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('PUT $_v/expert')).deepEquals({'fields': ['CRISPR', 'imaging'], 'available': true,
      'availability_note': '', 'institution': '', 'accepts_confidential': true, 'weekly_cap': 3});
    expect(find.text('Verified by your papers'), findsOneWidget);
    expect(find.text('Statistics: 2 verified papers'), findsOneWidget);
    await tapShown(tester, find.text('Stop being an expert'));
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    check(count(fake, 'DELETE $_v/expert')).equals(1);
  });
}
