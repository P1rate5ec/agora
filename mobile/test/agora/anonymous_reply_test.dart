import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/screens/questions_detail.dart';

import 'fake_http.dart';
import 'questions_test.dart' show full, host, post, tallView;

const _send = 'POST /v1/questions/q1/posts';

Future<FakeBackend> _open(WidgetTester tester, String? standing) async {
  tallView(tester);
  final page = {...full('q1', answers: [post('p1', 'An answer')]), 'reply_anonymous': standing};
  final fake = FakeBackend()
    ..on('GET /v1/questions/q1', page)
    ..on(_send, {...page, 'post_id': 'p2'});
  await tester.pumpWidget(host(fake.services(), const QuestionDetailScreen(questionId: 'q1')));
  await tester.pumpAndSettle();
  return fake;
}

bool _switch(WidgetTester tester, String label) =>
  tester.widget<CheckboxListTile>(find.widgetWithText(CheckboxListTile, label)).value!;

Future<void> _answer(WidgetTester tester) async {
  await tester.enterText(find.byKey(const Key('answer-field')), 'Mine');
  await tester.tap(find.byKey(const Key('post-answer')));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('a member already unnamed here starts anonymous, and is told so', (tester) async {
    final fake = await _open(tester, 'asker');
    check(_switch(tester, 'Answer anonymously')).isTrue();
    expect(find.text('Posting anonymously.'), findsOneWidget);
    await _answer(tester);
    check(fake.lastBody(_send)['anonymous']).equals(true);
  });

  testWidgets('choosing the name says what it may show, and is what is sent', (tester) async {
    final fake = await _open(tester, 'asker');
    await tester.tap(find.text('Answer anonymously'));
    await tester.pump();
    expect(find.text('Posting with your name. This may show that you asked this.'), findsOneWidget);
    await _answer(tester);
    check(fake.lastBody(_send)['anonymous']).equals(false);
    check(_switch(tester, 'Answer anonymously')).isTrue(); // the next post starts from the standing again
  });

  testWidgets('nobody unnamed here: switch off, nothing said, the server decides', (tester) async {
    final fake = await _open(tester, null);
    check(_switch(tester, 'Answer anonymously')).isFalse();
    expect(find.byKey(const Key('anonymous-note')), findsNothing);
    await _answer(tester);
    check(fake.lastBody(_send).containsKey('anonymous')).isFalse();
  });

  testWidgets('a reply starts the same way and keeps the choice when posting fails', (tester) async {
    final fake = await _open(tester, 'replied');
    await tester.tap(find.byKey(const Key('reply-p1')));
    await tester.pumpAndSettle();
    check(_switch(tester, 'Reply anonymously')).isTrue();
    await tester.tap(find.text('Reply anonymously'));
    await tester.pump();
    expect(find.text('Posting with your name. This may show which anonymous posts here are yours.'),
      findsOneWidget);
    fake.routes[_send] = (_) => http.Response('{"detail":"Try later"}', 500);
    await tester.enterText(find.byKey(const Key('reply-field-p1')), 'A reply');
    await tester.tap(find.byKey(const Key('send-reply-p1')));
    await tester.pumpAndSettle();
    check(_switch(tester, 'Reply anonymously')).isFalse();
    expect(find.text('A reply'), findsOneWidget);
    check(fake.lastBody(_send)['anonymous']).equals(false);
  });
}
