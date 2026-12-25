import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/api/questions.dart';
import 'package:zulip/agora/screens/questions.dart';
import 'package:zulip/agora/screens/questions_community_request.dart';
import 'package:zulip/agora/screens/questions_detail.dart';
import 'package:zulip/agora/services.dart';

import 'fake_http.dart';

Widget host(AgoraServices s, Widget child) =>
  AgoraScope(services: s, child: MaterialApp(home: child));

void tallView(WidgetTester tester) {
  tester.view.physicalSize = const Size(900, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

Map<String, Object?> community(String slug, {String status = 'approved', bool joined = false,
    String? role, int members = 12, String? note}) => {
  'slug': slug, 'name': 'Soil ${slug.toUpperCase()}', 'description': 'All about $slug',
  'fields': ['Ecology'], 'status': status, 'members': members, 'joined': joined, 'questions': 3,
  'role': role, 'from_profile': false, 'review_note': ?note,
};

Map<String, Object?> namedAuthor({Map<String, Object?>? flair}) => {
  'user_id': 'u-ana', 'display_name': 'Ana', 'anonymous': false, 'mine': false, 'flair': ?flair};

const anonAuthor = {'user_id': null, 'display_name': 'Anonymous member', 'anonymous': true,
  'mine': false, 'flair': {'label': 'Leaked rank'}};

Map<String, Object?> brief(String id, {Map<String, Object?>? by, String status = 'open'}) => {
  'id': id, 'title': 'How do you sample soil cores?', 'excerpt': 'Details', 'fields': ['Ecology'],
  'community': {'slug': 'soil', 'name': 'Soil science'},
  'communities': [{'slug': 'soil', 'name': 'Soil science'}], 'tags': <Object>[],
  'audience': 'members', 'group': null, 'anonymous': by == anonAuthor, 'author': by ?? namedAuthor(),
  'status': status, 'answer_count': 1, 'score': 2, 'answered': false,
  'created_at': '2026-12-09T10:00:00Z', 'last_activity_at': '2026-12-09T10:00:00Z',
  'edited_at': null, 'my_vote': 0, 'following': false, 'mine': false, 'removed_reason': null,
};

Map<String, Object?> full(String id, {required bool moderate}) => {
  ...brief(id, by: anonAuthor),
  'body': 'Body text', 'accepted_post_id': null, 'comment_sort': 'best', 'replies': <Object>[],
  'answers': [{
    'id': 'p1', 'kind': 'answer', 'parent_id': null, 'depth': 0, 'body': 'Anonymous answer',
    'status': 'visible', 'author': anonAuthor, 'score': 0, 'my_vote': 0, 'accepted': false,
    'created_at': '2026-12-09T11:00:00Z', 'edited_at': null, 'mine': false, 'removed_reason': null,
    'can': {'reply': true, 'edit': false, 'delete': false, 'vote': true, 'accept': false,
      'moderate': moderate},
    'replies': <Object>[]}],
  'can': {'answer': true, 'reply': true, 'edit': false, 'close': false, 'delete': false,
    'vote': true, 'accept': false, 'follow': true, 'moderate': moderate},
};

void main() {
  group('parsing', () {
    test('brief: community object, flair only on named authors, fields are not communities', () {
      final named = QuestionBrief.fromJson(brief('q1', by: namedAuthor(flair: {'label': 'Seedling', 'rank': 1})));
      check(named.community!.label).equals('a/soil');
      check(named.communities).length.equals(1);
      check(named.fields).deepEquals(['Ecology']);
      check(named.author.flair).equals('Seedling');
      check(QuestionBrief.fromJson(brief('q2', by: anonAuthor)).author.flair).isNull();
      check(QuestionBrief.fromJson({...brief('q3'), 'community': null, 'communities': <Object>[]}).community)
        .isNull();
      // Older servers: the one-item list.
      final old = Map<String, Object?>.of(brief('q4'))..remove('community');
      check(QuestionBrief.fromJson(old).community!.slug).equals('soil');
    });

    test('communities: rail, askable, own requests and profile fields', () {
      final c = QuestionCommunities.fromJson({
        'home': [community('mine', joined: true), community('run', role: 'owner'),
          community('wait', status: 'pending', role: 'owner'),
          community('nope', status: 'rejected', role: 'owner', note: 'Too close to a/soil')],
        'popular': [community('big', members: 900)],
        'fields': [{'slug': 'ecology', 'name': 'Ecology', 'from_profile': true}],
        'tags': ['sensors'],
      });
      check(c.rail.map((x) => x.slug)).deepEquals(['mine', 'run', 'big']);
      check(c.askable.map((x) => x.slug)).deepEquals(['mine', 'run']);
      check(c.requests.map((x) => x.slug)).deepEquals(['wait', 'nope']);
      check(c.requests.last.reviewNote).equals('Too close to a/soil');
      check(c.fields.single.fromProfile).isTrue();
      check(c.popular.single.members).equals(900);
      check(c.home[1].isAdmin).isTrue();
    });

    test('single community, can.moderate and admin calls', () async {
      final one = QuestionCommunity.fromJson({...community('soil', role: 'admin'), 'rules': '1. Be kind',
        'created_at': '2026-12-01T00:00:00Z', 'banned': false,
        'admins': [{'user_id': 'u1', 'role': 'owner', 'display_name': 'Ana'}]});
      check(one.rules).equals('1. Be kind');
      check(one.admins.single.role).equals('owner');
      check(QuestionFull.fromJson(full('q1', moderate: true)).can.moderate).isTrue();
      check(QuestionFull.fromJson(full('q1', moderate: true)).answers.single.can.moderate).isTrue();

      final fake = FakeBackend()
        ..on('POST /v1/questions/communities/soil/moderate', {'id': 'p1', 'kind': 'post', 'status': 'removed'})
        ..on('POST /v1/questions/communities/soil/bans', {'ban_id': 'b1', 'slug': 'soil'})
        ..on('GET /v1/questions/communities/soil/bans', {'items': [{'ban_id': 'b1',
          'display_name': 'Anonymous member', 'reason': 'spam', 'created_at': '2026-12-09T10:00:00Z'}]})
        ..on('PUT /v1/questions/communities/soil/join', {'slug': 'soil', 'joined': true, 'members': 13});
      final api = fake.services().agora.questions;
      check(await api.moderate('soil', kind: 'post', targetId: 'p1', removed: true, reason: 'off topic'))
        .equals('removed');
      check(fake.lastBody('POST /v1/questions/communities/soil/moderate')).deepEquals(
        {'kind': 'post', 'target_id': 'p1', 'removed': true, 'reason': 'off topic'});
      check(await api.ban('soil', kind: 'question', targetId: 'q1')).equals('b1');
      check((await api.bans('soil')).single.displayName).equals('Anonymous member');
      final j = await api.joinCommunity('soil', on: true);
      check(j.members).equals(13);
      check(fake.lastBody('PUT /v1/questions/communities/soil/join')).deepEquals({'on': true});
    });

    test('addresses in any script, 2 characters enough in Chinese, Japanese and Korean', () {
      for (final ok in ['экология', 'पर्यावरण', 'بيئة', 'génétique', '生態', 'かい', '생태', '生態-学']) {
        check(communitySlugError(ok)).isNull();
      }
      for (final bad in ['生', 'ab', 'бе', 'Экология', 'eco logy', 'eco_logy', 'эко--лог', '\u094dअब', 'a' * 41]) {
        check(communitySlugError(bad)).isNotNull();
      }
    });

    test('address validation matches the server rule', () {
      check(communitySlugError('soil-science')).isNull();
      check(communitySlugError('ab')).isNotNull();
      check(communitySlugError('Soil')).isNotNull();
      check(communitySlugError('soil--x')).isNotNull();
      check(communitySlugError('-soil')).isNotNull();
      check(communitySlugError('admin')).equals('That address is reserved');
      check(communityNameError('ab')).isNotNull();
    });
  });

  testWidgets('community header: filter by c, join toggles count, admin note and rules', (tester) async {
    tallView(tester);
    final fake = FakeBackend()
      ..on('GET /v1/questions/communities', {'home': [community('run', role: 'admin', joined: true)],
        'popular': [community('soil')], 'fields': <Object>[], 'tags': <Object>[]})
      ..on('GET /v1/questions/communities/soil', {...community('soil'), 'rules': 'Cite sources.'})
      ..on('GET /v1/questions/communities/run', {...community('run', role: 'admin', joined: true),
        'rules': ''})
      ..on('GET /v1/questions', {'items': [brief('q1', by: namedAuthor(flair: {'label': 'Seedling'}))]})
      ..on('PUT /v1/questions/communities/soil/join', {'slug': 'soil', 'joined': true, 'members': 13});
    await tester.pumpWidget(host(fake.services(), const QuestionsScreen()));
    await tester.pumpAndSettle();
    // Own communities first, then popular; card shows a/<slug> and the flair chip.
    double x(String k) => tester.getTopLeft(find.byKey(Key(k))).dx;
    check(x('community-run')).isLessThan(x('community-soil'));
    expect(find.text('a/soil'), findsWidgets);
    expect(find.text('Seedling'), findsOneWidget);

    await tester.tap(find.byKey(const Key('community-soil')));
    await tester.pumpAndSettle();
    check(fake.last('GET /v1/questions').url.queryParameters['c']).equals('soil');
    expect(find.text('Soil SOIL'), findsOneWidget);
    expect(find.text('All about soil'), findsOneWidget);
    expect(find.text('a/soil · 12 members'), findsOneWidget);
    expect(find.byKey(const Key('community-admin-note')), findsNothing);
    expect(find.text('Cite sources.'), findsNothing); // rules collapsed
    await tester.tap(find.text('Rules of a/soil'));
    await tester.pumpAndSettle();
    expect(find.text('Cite sources.'), findsOneWidget);

    await tester.tap(find.byKey(const Key('community-join')));
    await tester.pumpAndSettle();
    check(fake.lastBody('PUT /v1/questions/communities/soil/join')).deepEquals({'on': true});
    expect(find.text('a/soil · 13 members'), findsOneWidget);
    expect(find.text('Leave'), findsOneWidget);

    await tester.tap(find.byKey(const Key('community-run')));
    await tester.pumpAndSettle();
    expect(find.text('You are an admin of a/run'), findsOneWidget);
  });

  testWidgets('request form validates, sends, and lists requests with the review note', (tester) async {
    tallView(tester);
    final fake = FakeBackend()
      ..on('GET /v1/questions/communities', {'home': [
          community('nope', status: 'rejected', role: 'owner', note: 'Use a/soil instead')],
        'popular': <Object>[], 'fields': [{'slug': 'ecology', 'name': 'Ecology', 'from_profile': true}]})
      ..on('POST /v1/questions/communities', community('soil-cores', status: 'pending', role: 'owner'));
    await tester.pumpWidget(host(fake.services(), const RequestCommunityScreen()));
    await tester.pumpAndSettle();
    expect(find.textContaining('Agora staff review every community'), findsOneWidget);
    expect(find.text('Not approved: Use a/soil instead'), findsOneWidget);

    await tester.enterText(find.byKey(const Key('community-slug')), 'Soil Cores');
    await tester.enterText(find.byKey(const Key('community-name')), 'ab');
    await tester.tap(find.byKey(const Key('community-request-submit')));
    await tester.pumpAndSettle();
    expect(find.text('3 to 40 lower-case letters, digits or single hyphens'), findsOneWidget);
    expect(find.text('At least 3 characters'), findsOneWidget);
    check(fake.requests.where((r) => r.method == 'POST')).isEmpty();

    await tester.enterText(find.byKey(const Key('community-slug')), 'admin');
    await tester.pump();
    expect(find.text('That address is reserved'), findsOneWidget);

    await tester.enterText(find.byKey(const Key('community-slug')), 'soil-cores');
    await tester.enterText(find.byKey(const Key('community-name')), 'Soil cores');
    await tester.enterText(find.byKey(const Key('community-description')), 'Coring methods');
    await tester.enterText(find.byKey(const Key('community-rules')), 'Be kind');
    await tester.tap(find.text('Ecology'));
    await tester.pump();
    await tester.tap(find.byKey(const Key('community-request-submit')));
    await tester.pumpAndSettle();
    check(fake.lastBody('POST /v1/questions/communities')).deepEquals({'slug': 'soil-cores',
      'name': 'Soil cores', 'description': 'Coring methods', 'rules': 'Be kind', 'fields': ['Ecology']});
  });

  testWidgets('admin menu only with can.moderate; never shows who wrote an anonymous post', (tester) async {
    tallView(tester);
    final fake = FakeBackend()..on('GET /v1/questions/q1', full('q1', moderate: false));
    await tester.pumpWidget(host(fake.services(), const QuestionDetailScreen(questionId: 'q1')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('admin-menu-q1')), findsNothing);
    expect(find.byKey(const Key('admin-menu-p1')), findsNothing);
    expect(find.text('Leaked rank'), findsNothing); // no flair on anonymous writers

    fake
      ..on('GET /v1/questions/q1', full('q1', moderate: true))
      ..on('POST /v1/questions/communities/soil/moderate', {'id': 'p1', 'kind': 'post', 'status': 'removed'})
      ..on('POST /v1/questions/communities/soil/bans', {'ban_id': 'b1', 'slug': 'soil'});
    await tester.pumpWidget(const SizedBox());
    await tester.pumpWidget(host(fake.services(), const QuestionDetailScreen(questionId: 'q1')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('admin-menu-q1')), findsOneWidget);
    expect(find.byKey(const Key('admin-menu-p1')), findsOneWidget);
    expect(find.textContaining('u-'), findsNothing);

    await tester.tap(find.byKey(const Key('admin-menu-p1')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Remove'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('reason-text')), 'off topic');
    await tester.tap(find.byKey(const Key('reason-confirm')));
    await tester.pumpAndSettle();
    check(fake.lastBody('POST /v1/questions/communities/soil/moderate')).deepEquals(
      {'kind': 'post', 'target_id': 'p1', 'removed': true, 'reason': 'off topic'});

    await tester.tap(find.byKey(const Key('admin-menu-q1')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Ban from a/soil'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('reason-confirm')));
    await tester.pumpAndSettle();
    check(fake.lastBody('POST /v1/questions/communities/soil/bans')).deepEquals(
      {'kind': 'question', 'target_id': 'q1', 'reason': ''});
    for (final r in fake.requests) {
      check(r.body).not((it) => it.contains('user_id'));
    }
  });
}
