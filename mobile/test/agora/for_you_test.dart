import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/screens/home_feed.dart';

import 'fake_http.dart';
import 'screen_helpers.dart';

const _why = {'lead': 'match', 'source': 'similar',
  'reasons': [{'code': 'match', 'share': 0.62}, {'code': 'field', 'share': 0.2, 'fields': ['biology', 'physics']},
    {'code': 'tie', 'share': 0.1, 'tie': 'group'}, {'code': 'brand_new', 'share': 0.08}],
  'adjustments': [{'code': 'out_of_network', 'factor': 0.8}, {'code': 'brand_new', 'factor': 0.5}]};

Map<String, Object?> _post(String id, {Object? why, String user = 'u2'}) => {'id': id, 'account_id': 'a$id',
  'text': 'Post $id', 'author': {'user_id': user, 'display_name': 'Bob'}, 'why': ?why};

void main() {
  late FakeBackend fake;

  setUp(() => fake = FakeBackend()
    ..on('GET /v1/feed/home', {'items': [for (var i = 0; i < 5; i++) _post('h$i')], 'feed_linked': true})
    ..on('GET /v1/feed/for-you', {'items': [_post('s1', why: _why), _post('s2')], 'feed_linked': true,
      'ranker': 'personal', 'personalized': true, 'cold_start': false})
    ..on('POST /v1/feed/posts/s1/feedback', {'status_id': 's1', 'feedback': 'less'})
    ..on('DELETE /v1/feed/posts/s1/feedback', {'status_id': 's1', 'feedback': null}));

  Future<void> forYou(WidgetTester tester) async {
    await tester.pumpWidget(screen(fake.services(), const HomeFeedScreen()));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('feed-tab-for_you')));
    await tester.pumpAndSettle();
  }

  testWidgets('a For you post says why, strongest reason first, and leaves out codes it does not know',
      (tester) async {
    await forYou(tester);
    expect(find.text('Picked for you from your research profile and your network.'), findsOneWidget);
    expect(find.textContaining('Why this post?'), findsOneWidget); // s2 has no explanation
    expect(find.textContaining('Bob is a strong research match for you.'), findsOneWidget);
    expect(find.textContaining('of its score'), findsNothing);
    await tapShown(tester, find.byKey(const Key('why-s1')));
    expect(find.text('You and the author match as researchers · 62% of its score'), findsOneWidget);
    expect(find.text('Shared field: biology, physics · 20% of its score'), findsOneWidget);
    expect(find.text('You share a group with the author · 10% of its score'), findsOneWidget);
    expect(find.text("From someone you don't follow, so it ranks a little lower."), findsOneWidget);
    expect(find.textContaining('of its score'), findsNWidgets(3));
    expect(find.textContaining('brand_new'), findsNothing);
  });

  testWidgets('show less folds the post into a note that can be undone', (tester) async {
    await forYou(tester);
    await tapShown(tester, find.byKey(const Key('why-s1')));
    await tapShown(tester, find.text('Show less like this'));
    check(fake.lastBody('POST /v1/feed/posts/s1/feedback')).deepEquals({'kind': 'less'});
    expect(find.text('Post s1'), findsNothing);
    expect(find.text("Hidden. You'll see less like this."), findsOneWidget);
    await tapShown(tester, find.text('Undo'));
    check(count(fake, 'DELETE /v1/feed/posts/s1/feedback')).equals(1);
    expect(find.text('Post s1'), findsOneWidget);
  });

  testWidgets('show more can be taken back; a refusal is said on the post', (tester) async {
    await forYou(tester);
    await tapShown(tester, find.byKey(const Key('why-s1')));
    await tapShown(tester, find.text('Show more like this'));
    check(fake.lastBody('POST /v1/feed/posts/s1/feedback')).deepEquals({'kind': 'more'});
    expect(find.textContaining("You'll see more like this."), findsOneWidget);
    await tapShown(tester, find.text('Show more like this'));
    check(count(fake, 'DELETE /v1/feed/posts/s1/feedback')).equals(1);
    fake.on('POST /v1/feed/posts/s1/feedback', http.Response('{"detail":"x"}', 500));
    await tapShown(tester, find.text('Show less like this'));
    expect(find.textContaining('Could not save that.'), findsOneWidget);
    expect(find.text('Post s1'), findsOneWidget);
  });

  testWidgets('without the personal ranker there is no explanation and no note', (tester) async {
    fake.on('GET /v1/feed/for-you', {'items': [_post('s2')], 'feed_linked': true, 'ranker': 'classic'});
    await forYou(tester);
    expect(find.text('Post s2'), findsOneWidget);
    expect(find.textContaining('Why this post?'), findsNothing);
    expect(find.textContaining('Picked for you from'), findsNothing);
  });

  group('suggested for you', () {
    setUp(() => fake
      ..on('GET /v1/feed/suggestions', {
        'people': [{'user_id': 'u7', 'display_name': 'Cleo', 'why': 'You both use MCMC'}],
        'groups': [{'group_id': 'g1', 'name': 'Priors (discuss)', 'status_id': 's9'}, {'group_id': 'g2', 'name': 'Cells'}]})
      ..on('GET /v1/feed/following', {'following': {'u7': false}}));

    Future<void> home(WidgetTester tester) async {
      await tester.pumpWidget(screen(fake.services(), const HomeFeedScreen()));
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(find.text('Cells'), 200, scrollable: find.descendant(
        of: find.byType(ListView), matching: find.byType(Scrollable)).first);
      await tester.pumpAndSettle();
    }

    testWidgets('people can be followed, and a refusal puts the button back', (tester) async {
      fake.on('POST /v1/feed/follow/u7', {'following': true});
      await home(tester);
      expect(find.text('You both use MCMC'), findsOneWidget);
      expect(find.text('Priors'), findsOneWidget);
      check(fake.last('GET /v1/feed/following').url.queryParameters['user_ids']).equals('u7');
      expect(find.bySemanticsLabel('Follow Cleo'), findsOneWidget);
      await tapShown(tester, find.byKey(const Key('follow-u7')));
      expect(find.widgetWithText(OutlinedButton, 'Following'), findsOneWidget);
      await tapShown(tester, find.byKey(const Key('follow-u7'))); // DELETE has no route: refused
      expect(find.widgetWithText(OutlinedButton, 'Following'), findsOneWidget);
      expect(find.textContaining("Couldn't update the follow."), findsOneWidget);
    });

    testWidgets('a group without a post is asked to join', (tester) async {
      fake.on('POST /v1/groups/g2/join-requests', {'ok': true});
      await home(tester);
      await tapShown(tester, find.byKey(const Key('join-g2')));
      check(count(fake, 'POST /v1/groups/g2/join-requests')).equals(1);
      expect(find.text('Asked'), findsOneWidget);
    });

    testWidgets('they show with an empty feed too, but not on Saved', (tester) async {
      fake
        ..on('GET /v1/feed/home', {'items': <Object>[], 'feed_linked': true})
        ..on('GET /v1/feed/bookmarks', {'items': <Object>[], 'feed_linked': true});
      await home(tester);
      expect(find.text('Suggested for you'), findsOneWidget);
      expect(find.textContaining('Your feed is empty'), findsOneWidget);
      await tapShown(tester, find.byKey(const Key('feed-tab-saved')));
      expect(find.text('Suggested for you'), findsNothing);
    });

    testWidgets('nothing shows when there is none to offer', (tester) async {
      fake.routes.remove('GET /v1/feed/suggestions');
      await tester.pumpWidget(screen(fake.services(), const HomeFeedScreen()));
      await tester.pumpAndSettle();
      expect(find.text('Suggested for you'), findsNothing);
      expect(find.byType(SnackBar), findsNothing);
    });

    testWidgets('fits a small phone at twice the text size', (tester) async {
      usePhone(tester);
      await tester.pumpWidget(screen(fake.services(), const HomeFeedScreen(), textScale: 2));
      await tester.pumpAndSettle();
      final list = find.descendant(of: find.byType(ListView), matching: find.byType(Scrollable)).last;
      await tester.scrollUntilVisible(find.text('Cells'), 200, scrollable: list);
      await tester.drag(list, const Offset(0, 9000));
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('feed-tab-for_you')));
      await tester.scrollUntilVisible(find.byKey(const Key('why-s1')), 200, scrollable: list);
      await tapShown(tester, find.byKey(const Key('why-s1')));
      await tester.scrollUntilVisible(find.text('How For you works'), 200, scrollable: list);
    });
  });
}
