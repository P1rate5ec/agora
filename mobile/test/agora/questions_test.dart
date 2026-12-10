import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/push/push.dart';
import 'package:zulip/agora/screens/questions.dart';
import 'package:zulip/agora/screens/questions_ask.dart';
import 'package:zulip/agora/screens/questions_detail.dart';
import 'package:zulip/agora/services.dart';
import 'package:zulip/agora/shell.dart';

import 'fake_http.dart';

Widget host(AgoraServices s, Widget child) =>
  AgoraScope(services: s, child: MaterialApp(home: child));

Map<String, Object?> author(String name, {bool anonymous = false, bool mine = false}) => anonymous
  ? {'user_id': null, 'display_name': 'Anonymous member', 'anonymous': true, 'mine': false}
  : {'user_id': 'u-$name', 'display_name': name, 'anonymous': false, 'mine': mine};

Map<String, Object?> brief(String id, String title, {int score = 0, int answers = 0,
    Map<String, Object?>? by, bool answered = false}) => {
  'id': id, 'title': title, 'excerpt': 'About $title', 'fields': ['Ecology'],
  'communities': [{'slug': 'ecology', 'name': 'Ecology'}], 'tags': ['field-work'],
  'audience': 'members', 'group': null, 'anonymous': false, 'author': by ?? author('Ana'),
  'status': 'open', 'answer_count': answers, 'score': score, 'answered': answered,
  'created_at': '2026-12-09T10:00:00Z', 'last_activity_at': '2026-12-09T10:00:00Z',
  'edited_at': null, 'my_vote': 0, 'following': false, 'mine': false, 'removed_reason': null,
};

Map<String, Object?> post(String id, String body, {String kind = 'answer', String? parent,
    int depth = 0, List<Map<String, Object?>> replies = const [], Map<String, Object?>? by,
    bool accepted = false}) => {
  'id': id, 'kind': kind, 'parent_id': parent, 'depth': depth, 'body': body, 'status': 'visible',
  'author': by ?? author('Bo'), 'score': 1, 'my_vote': 0, 'accepted': accepted,
  'created_at': '2026-12-09T11:00:00Z', 'edited_at': null, 'mine': false, 'removed_reason': null,
  'can': {'reply': true, 'edit': false, 'delete': false, 'vote': true, 'accept': false},
  'replies': replies,
};

Map<String, Object?> full(String id, {List<Map<String, Object?>> answers = const [],
    Map<String, Object?>? by}) => {
  ...brief(id, 'How do you calibrate soil sensors?', score: 4, answers: answers.length, by: by),
  'body': 'Line one\n<b>not bold</b>', 'accepted_post_id': null, 'comment_sort': 'best',
  'answers': answers, 'replies': <Object>[],
  'can': {'answer': true, 'reply': true, 'edit': false, 'close': false, 'delete': false,
    'vote': true, 'accept': false, 'follow': true},
};

void tallView(WidgetTester tester) {
  tester.view.physicalSize = const Size(900, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

String? score(WidgetTester tester) => tester.widget<Text>(find.byKey(const Key('score-q1'))).data;

void main() {
  group('client', () {
    test('list sends sort, window, scope and community; parses the page', () async {
      final fake = FakeBackend()..on('GET /v1/questions',
        {'items': [brief('q1', 'First question here')], 'next_cursor': 20});
      final page = await fake.services().agora.questions.list(scope: 'home', sort: 'top', t: 'week',
        community: 'ecology', q: ' soil ');
      check(fake.last('GET /v1/questions').url.queryParameters).deepEquals({
        'scope': 'home', 'sort': 'top', 't': 'week', 'c': 'ecology', 'q': 'soil', 'limit': '20'});
      check(page.items.single.communities.single.label).equals('a/ecology');
      check(page.nextCursor).equals(20);
    });

    test('reply, vote and report bodies', () async {
      final fake = FakeBackend()
        ..on('POST /v1/questions/q1/posts', {...full('q1'), 'post_id': 'p9'})
        ..on('PUT /v1/questions/posts/p1/vote', {'target_id': 'p1', 'score': 3, 'my_vote': -1})
        ..on('POST /v1/questions/posts/p1/report', {'ok': true});
      final api = fake.services().agora.questions;
      final q = await api.write('q1', 'Thanks', parentId: 'p1', anonymous: true);
      check(q.postId).equals('p9');
      check(fake.lastBody('POST /v1/questions/q1/posts')).deepEquals(
        {'body': 'Thanks', 'parent_id': 'p1', 'kind': 'reply', 'anonymous': true});
      final v = await api.votePost('p1', -1);
      check(v.score).equals(3);
      check(fake.lastBody('PUT /v1/questions/posts/p1/vote')).deepEquals({'value': -1});
      await api.reportPost('p1', reason: 'spam');
      check(fake.lastBody('POST /v1/questions/posts/p1/report')).deepEquals({'reason': 'spam', 'details': ''});
    });

    test('question notifications open the Questions tab', () {
      for (final k in ['questions.answer', 'questions.reply', 'questions.accepted']) {
        check(tabForNotificationKind(k)).equals(AgoraTab.questions);
      }
      check(tabForNotificationKind('request_received')).equals(AgoraTab.discover);
    });
  });

  testWidgets('list renders and re-sorts with the sort chips', (tester) async {
    tallView(tester);
    final fake = FakeBackend()
      ..on('GET /v1/questions/communities', {'home': [{'slug': 'ecology', 'name': 'Ecology',
        'questions': 2, 'joined': true}], 'popular': <Object>[], 'tags': <Object>[]});
    fake.routes['GET /v1/questions'] = (req) => {'items': req.url.queryParameters['sort'] == 'new'
      ? [brief('q2', 'Newer question title'), brief('q1', 'Hotter question title', score: 9)]
      : [brief('q1', 'Hotter question title', score: 9), brief('q2', 'Newer question title')],
      'next_cursor': null};
    await tester.pumpWidget(host(fake.services(), const QuestionsScreen()));
    await tester.pumpAndSettle();
    expect(find.text('a/ecology'), findsWidgets);
    double y(String t) => tester.getTopLeft(find.text(t)).dy;
    check(y('Hotter question title')).isLessThan(y('Newer question title'));
    check(fake.last('GET /v1/questions').url.queryParameters['sort']).equals('hot');

    await tester.tap(find.byKey(const Key('sort-new')));
    await tester.pumpAndSettle();
    check(fake.last('GET /v1/questions').url.queryParameters['sort']).equals('new');
    check(y('Newer question title')).isLessThan(y('Hotter question title'));

    await tester.tap(find.byKey(const Key('sort-top')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('time-month')));
    await tester.pumpAndSettle();
    check(fake.last('GET /v1/questions').url.queryParameters)
      ..['sort'].equals('top')
      ..['t'].equals('month');

    await tester.tap(find.byKey(const Key('community-ecology')));
    await tester.pumpAndSettle();
    check(fake.last('GET /v1/questions').url.queryParameters['c']).equals('ecology');
    expect(find.text('Leave'), findsOneWidget);
  });

  testWidgets('voting updates the score', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/questions/communities', {'home': <Object>[], 'popular': <Object>[]})
      ..on('GET /v1/questions', {'items': [brief('q1', 'Vote on this question', score: 5)]})
      ..on('PUT /v1/questions/q1/vote', {'target_id': 'q1', 'score': 6, 'my_vote': 1});
    await tester.pumpWidget(host(fake.services(), const QuestionsScreen()));
    await tester.pumpAndSettle();
    check(score(tester)).equals('5');
    await tester.tap(find.byKey(const Key('vote-up-q1')));
    await tester.pumpAndSettle();
    check(fake.lastBody('PUT /v1/questions/q1/vote')).deepEquals({'value': 1});
    check(score(tester)).equals('6');

    // Tapping the active arrow again clears the vote.
    fake.on('PUT /v1/questions/q1/vote', {'target_id': 'q1', 'score': 5, 'my_vote': 0});
    await tester.tap(find.byKey(const Key('vote-up-q1')));
    await tester.pumpAndSettle();
    check(fake.lastBody('PUT /v1/questions/q1/vote')).deepEquals({'value': 0});
    check(score(tester)).equals('5');
  });

  testWidgets('collapsing a post hides its replies; anonymous author is shown as such', (tester) async {
    tallView(tester);
    final fake = FakeBackend()..on('GET /v1/questions/q1', full('q1', by: author('x', anonymous: true),
      answers: [post('p1', 'Top answer text', replies: [
        post('p2', 'Nested reply text', kind: 'reply', parent: 'p1', depth: 1, replies: [
          post('p3', 'Deeper reply text', kind: 'reply', parent: 'p2', depth: 2)]),
      ])]));
    await tester.pumpWidget(host(fake.services(), const QuestionDetailScreen(questionId: 'q1')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Anonymous member'), findsOneWidget);
    expect(find.textContaining('u-'), findsNothing);
    // Plain text: markup is shown as typed.
    expect(find.text('Line one\n<b>not bold</b>'), findsOneWidget);
    expect(find.text('Nested reply text'), findsOneWidget);
    expect(find.text('Deeper reply text'), findsOneWidget);

    await tester.tap(find.byKey(const Key('post-header-p1')));
    await tester.pumpAndSettle();
    expect(find.text('Top answer text'), findsNothing);
    expect(find.text('Nested reply text'), findsNothing);
    expect(find.text('Deeper reply text'), findsNothing);
    expect(find.textContaining('2 replies hidden'), findsOneWidget);

    await tester.tap(find.byKey(const Key('post-header-p1')));
    await tester.pumpAndSettle();
    expect(find.text('Deeper reply text'), findsOneWidget);

    // The thread line beside p2's replies collapses p2 only.
    await tester.tap(find.byKey(const Key('thread-line-p2')));
    await tester.pumpAndSettle();
    expect(find.text('Top answer text'), findsOneWidget);
    expect(find.text('Nested reply text'), findsNothing);
    expect(find.text('Deeper reply text'), findsNothing);
  });

  testWidgets("a younger member's 403 on answer shows the server's message", (tester) async {
    tallView(tester);
    const msg = 'Younger members can only answer questions from people the safety rules allow.';
    final fake = FakeBackend()..on('GET /v1/questions/q1', full('q1'));
    fake.routes['POST /v1/questions/q1/posts'] = (_) => http.Response('{"detail":"$msg"}', 403);
    await tester.pumpWidget(host(fake.services(), const QuestionDetailScreen(questionId: 'q1')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('answer-field')), 'My answer');
    await tester.tap(find.byKey(const Key('post-answer')));
    await tester.pumpAndSettle();
    expect(find.text(msg), findsOneWidget);
    check(fake.lastBody('POST /v1/questions/q1/posts')).deepEquals(
      {'body': 'My answer', 'kind': 'answer', 'anonymous': false});
  });

  testWidgets('answering shows the new answer from the returned page', (tester) async {
    tallView(tester);
    final fake = FakeBackend()
      ..on('GET /v1/questions/q1', full('q1'))
      ..on('POST /v1/questions/q1/posts', {...full('q1', answers: [post('p5', 'Fresh answer')]), 'post_id': 'p5'});
    await tester.pumpWidget(host(fake.services(), const QuestionDetailScreen(questionId: 'q1')));
    await tester.pumpAndSettle();
    expect(find.text('No answers yet.'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('answer-field')), 'Fresh answer');
    await tester.tap(find.byKey(const Key('answer-anonymous')));
    await tester.tap(find.byKey(const Key('post-answer')));
    await tester.pumpAndSettle();
    check(fake.lastBody('POST /v1/questions/q1/posts')['anonymous']).equals(true);
    expect(find.text('Fresh answer'), findsOneWidget);
  });

  testWidgets('ask form shows similar questions while typing, then posts', (tester) async {
    tallView(tester);
    final fake = FakeBackend()
      ..on('GET /v1/questions/communities', {'home': [{'slug': 'ecology', 'name': 'Ecology',
        'status': 'approved', 'joined': true}], 'popular': <Object>[],
        'fields': [{'slug': 'ecology', 'name': 'Ecology', 'from_profile': true}], 'tags': <Object>[]})
      ..on('GET /v1/questions/communities/ecology', {'slug': 'ecology', 'name': 'Ecology',
        'status': 'approved', 'joined': true, 'rules': 'Cite your sources.'})
      ..on('GET /v1/questions/similar', {'items': [
        {'id': 'q7', 'title': 'Calibrating cheap soil sensors', 'answer_count': 3, 'answered': true}]})
      ..on('POST /v1/questions', full('q8'))
      ..on('GET /v1/questions/q8', full('q8'));
    await tester.pumpWidget(host(fake.services(), const AskQuestionScreen()));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('ask-title')), 'How to calibrate soil sensors');
    await tester.pump(const Duration(milliseconds: 500));
    await tester.pumpAndSettle();
    expect(find.text('Similar questions'), findsOneWidget);
    expect(find.text('Calibrating cheap soil sensors'), findsOneWidget);
    check(fake.last('GET /v1/questions/similar').url.queryParameters['title'])
      .equals('How to calibrate soil sensors');

    await tester.tap(find.byKey(const Key('ask-community-ecology')));
    await tester.pumpAndSettle();
    expect(find.text('Cite your sources.'), findsOneWidget); // the community's rules, shown when picked
    await tester.tap(find.byKey(const Key('ask-field-Ecology')));
    await tester.enterText(find.byKey(const Key('ask-tag')), 'sensors');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pump();
    await tester.tap(find.byKey(const Key('ask-anonymous')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('ask-submit')));
    await tester.pumpAndSettle();
    check(fake.lastBody('POST /v1/questions')).deepEquals({'title': 'How to calibrate soil sensors',
      'body': '', 'fields': ['Ecology'], 'tags': ['sensors'], 'audience': 'members', 'anonymous': true,
      'community': 'ecology'});
    expect(find.text('Question'), findsOneWidget); // replaced by the new question's page
  });

  testWidgets('Questions is a bottom tab of the shell', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/feed/home', {'items': <Object>[], 'feed_linked': true})
      ..on('GET /v1/questions/communities', {'home': <Object>[], 'popular': <Object>[]})
      ..on('GET /v1/questions', {'items': [brief('q1', 'A question in the tab')]});
    final s = fake.services();
    await tester.pumpWidget(host(s, const AgoraShell(chats: Text('CHATS'))));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Questions'));
    await tester.pumpAndSettle();
    expect(find.text('A question in the tab'), findsOneWidget);
    check(find.text('Questions').evaluate().length).equals(2); // app bar title + tab label
    expect(find.text('CHATS', skipOffstage: false), findsOneWidget);
  });
}
