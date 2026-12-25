import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/features/front_desk.dart';
import 'package:zulip/agora/features/front_desk_question.dart';

import 'everything.dart';
import 'everything_tools.dart';
import 'fake_http.dart';
import 'screen_helpers.dart';

const _v = '/v1/frontdesk';
const _q = '$_v/desks/d1/questions';

void main() {
  late FakeBackend fake;

  Future<void> open(WidgetTester tester, Widget w) async {
    usePhone(tester);
    await tester.pumpWidget(const SizedBox());
    await tester.pumpWidget(screen(fake.services(), w));
    await tester.pumpAndSettle();
  }

  setUp(() => fake = everything());

  testWidgets('my desks: an invitation is accepted or left under my own name; a desk is opened', (tester) async {
    fake
      ..on('POST $_v/desks/d2/staff/accept', deskJson('d2'))
      ..on('DELETE $_v/desks/d2/staff/u1', {'left': true})
      ..on('POST $_v/desks', deskJson('d1', more: {'status': 'pending_verification'}));
    await open(tester, const FrontDeskScreen());
    expect(find.text('2 questions wait for you'), findsOneWidget);
    await tapShown(tester, find.text('Accept'));
    check(count(fake, 'POST $_v/desks/d2/staff/accept')).equals(1);
    await tapShown(tester, find.text('No thanks'));
    check(count(fake, 'DELETE $_v/desks/d2/staff/u1')).equals(1);
    await tapShown(tester, find.text('Open another desk'));
    await tester.enterText(find.widgetWithText(TextField, 'Your paper'), ' 10.1/x ');
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_v/desks')).deepEquals({'identifier': '10.1/x'});
    expect(find.byType(DeskScreen), findsOneWidget);
  });

  testWidgets('the queue: approve a draft, warn about a private note, answer, set aside', (tester) async {
    fake
      ..on('POST $_q/fq1/approve', deskQuestionJson('fq1', 'resolved'))
      ..on('POST $_q/fq2/answer', deskQuestionJson('fq2', 'resolved'))
      ..on('POST $_q/fq2/dismiss', deskQuestionJson('fq2', 'dismissed'));
    await open(tester, const DeskScreen(deskId: 'd1'));
    check(fake.last('GET $_q').url.queryParameters).deepEquals({'status': 'escalated', 'limit': '30', 'offset': '0'});
    expect(find.text('Draft. The reader has not seen it.'), findsOneWidget);
    expect(find.textContaining('based on a private note'), findsOneWidget);
    await tapShown(tester, find.text('Send as it is'));
    check(fake.lastBody('POST $_q/fq1/approve')).deepEquals({'publish': false});
    await tester.scrollUntilVisible(find.text('Answer'), 200, scrollable: find.byType(Scrollable).last);
    await tapShown(tester, find.text('Answer'));
    await tester.enterText(find.widgetWithText(TextField, 'Your answer'), 'Five.');
    await tapShown(tester, find.text('Keep as a note for next time'));
    await tapShown(tester, find.text('Readers may see it'));
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_q/fq2/answer')).deepEquals({'text': 'Five.', 'publish': false, 'save_as_note': true,
      'quotable': true, 'replace': false, 'from_draft': false});
    await tester.scrollUntilVisible(find.text('More').last, 200, scrollable: find.byType(Scrollable).last);
    await tapShown(tester, find.text('More').last);
    await tester.tap(find.text('Set aside without an answer'));
    await tester.pumpAndSettle();
    check(calls(fake).where((c) => c.endsWith('/dismiss'))).isNotEmpty();
  });

  testWidgets('a new draft that repeats a private note says so; answered questions are corrected or shown', (tester) async {
    var status = 'escalated';
    var draft = '';
    fake
      ..routes['GET $_q/fq2'] = ((_) => deskQuestionJson('fq2', status, more: {'draft_answer': draft}))
      ..routes['POST $_q/fq2/draft'] = ((_) {
        draft = 'Five.';
        return {...deskQuestionJson('fq2', status, more: {'draft_answer': draft}), 'repeats_private_note': true};
      })
      ..on('POST $_q/fq2/publish', {'ok': true})
      ..on('POST $_q/fq2/answer', {'ok': true});
    await open(tester, const DeskQuestionScreen(deskId: 'd1', questionId: 'fq2'));
    await tapShown(tester, find.text('Draft with AI'));
    expect(find.textContaining('repeats words from a private note'), findsOneWidget);
    await tapShown(tester, find.text('Edit first'));
    expect(find.textContaining('written with AI help'), findsOneWidget);
    await tester.enterText(find.widgetWithText(TextField, 'Your answer'), 'Five or so.');
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_q/fq2/answer')['from_draft']).equals(true);
    status = 'resolved';
    await open(tester, const DeskQuestionScreen(key: Key('again'), deskId: 'd1', questionId: 'fq2'));
    await tapShown(tester, find.text('Show on the page'));
    check(fake.lastBody('POST $_q/fq2/publish')).deepEquals({'published': true});
    await tapShown(tester, find.text('Correct'));
    await tester.enterText(find.widgetWithText(TextField, 'Your answer'), 'Six.');
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_q/fq2/answer')['replace']).equals(true);
  });

  testWidgets('no AI draft where the reader was told that no AI answers; AI help is named', (tester) async {
    fake.on('GET $_q/fq2', deskQuestionJson('fq2', 'escalated', more: {'ai_ok': false}));
    await open(tester, const DeskQuestionScreen(deskId: 'd1', questionId: 'fq2'));
    expect(find.text('Draft with AI'), findsNothing);
    expect(find.textContaining('told that no AI answers here'), findsOneWidget);
    fake.on('GET $_q/fq2', deskQuestionJson('fq2', 'resolved', more: {'answered_by': 'assisted'}));
    await open(tester, const DeskQuestionScreen(key: Key('again'), deskId: 'd1', questionId: 'fq2'));
    expect(find.textContaining('Written with AI help'), findsOneWidget);
  });

  testWidgets('away mode, its message and the summary', (tester) async {
    fake
      ..on('PATCH $_v/desks/d1', deskJson('d1'))
      ..on('POST $_v/desks/d1/digest/send', {'sent': 0});
    await open(tester, const DeskScreen(deskId: 'd1', initialTab: 1));
    await tapShown(tester, find.byKey(const Key('desk-away')));
    check(fake.lastBody('PATCH $_v/desks/d1')).deepEquals({'away': false});
    await tapShown(tester, find.text('Change the message'));
    await tester.enterText(find.byKey(const Key('write-text')), 'Back in May.');
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('PATCH $_v/desks/d1')).deepEquals({'away_message': 'Back in May.'});
    await tapShown(tester, find.text('One summary a day'));
    check(fake.lastBody('PATCH $_v/desks/d1')).deepEquals({'digest': 'instant'});
    await tapShown(tester, find.text('Send me a summary now'));
    expect(find.text('Nothing new since the last summary.'), findsOneWidget);
    await tester.scrollUntilVisible(find.textContaining("on Agora's website"), 200, scrollable: find.byType(Scrollable).last);
  });

  testWidgets('what I asked: the answer names the AI, a waiting one is taken back', (tester) async {
    fake.on('POST $_v/public/roots/questions/aq1/withdraw', {'withdrawn': true});
    await open(tester, const FrontDeskScreen(initialTab: FrontDeskScreen.askedTab));
    expect(find.text('One metre.'), findsOneWidget);
    expect(find.text('AI'), findsOneWidget);
    await tapShown(tester, find.text('Take back'));
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    check(fake.lastBody('POST $_v/public/roots/questions/aq1/withdraw')).deepEquals({'asker_token': ''});
  });
}
