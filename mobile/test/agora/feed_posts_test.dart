import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/api/feed_models.dart';
import 'package:zulip/agora/screens/compose_post.dart';
import 'package:zulip/agora/screens/feed_settings.dart';
import 'package:zulip/agora/screens/home_feed.dart';
import 'package:zulip/agora/screens/post_thread.dart';
import 'package:zulip/agora/widgets/post_list.dart';

import 'fake_http.dart';
import 'screen_helpers.dart';

Map<String, Object?> post(String id, {String text = 'Hello', bool mine = false, String visibility = 'public',
    String warning = '', String? replyTo, int replies = 0, List<Object> media = const [], String user = 'u2'}) => {
  'id': id, 'account_id': 'acc-$user', 'text': text, 'created_at': '2026-12-20T10:00:00Z', 'replies': replies,
  'reblogs': 0, 'favourites': 2, 'author': {'user_id': user, 'display_name': 'Bob'}, 'visibility': visibility,
  'spoiler_text': warning, 'in_reply_to_id': replyTo, 'media': media, 'mine': mine, 'favourited': false,
  'reblogged': false, 'bookmarked': false,
};

Map<String, Object?> page(List<Object> items, {String? next, bool linked = true}) =>
  {'items': items, 'feed_linked': linked, 'next_max_id': next};

http.Response fail(int status, Object detail) => http.Response(jsonEncode({'detail': detail}), status);

final png = base64Decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==');

void main() {
  late FakeBackend fake;
  setUp(() => fake = FakeBackend());

  Future<void> home(WidgetTester tester) async {
    await tester.pumpWidget(screen(fake.services(), const HomeFeedScreen()));
    await tester.pumpAndSettle();
  }

  testWidgets('like and save act through Agora, show at once and go back when refused', (tester) async {
    fake
      ..on('GET /v1/feed/home', page([post('s1')]))
      ..on('POST /v1/feed/posts/s1/like', {'favourited': true, 'favourites': 7})
      ..on('DELETE /v1/feed/posts/s1/like', fail(500, 'x'));
    await home(tester);
    await tester.tap(find.byTooltip('Like'));
    await tester.pumpAndSettle();
    expect(find.text('7'), findsOneWidget);
    await tester.tap(find.byTooltip('Unlike'));
    await tester.pumpAndSettle();
    expect(find.byTooltip('Unlike'), findsOneWidget); // still liked
    expect(find.textContaining("Couldn't update the like."), findsOneWidget);
    fake.on('POST /v1/feed/posts/s1/bookmark', {'bookmarked': true});
    await tester.tap(find.byTooltip('Save'));
    await tester.pumpAndSettle();
    expect(find.byTooltip('Remove from saved'), findsOneWidget);
    check(calls(fake).where((c) => c.contains('/api/v1/'))).isEmpty(); // never the feed engine
  });

  testWidgets('repost asks first; a followers-only post cannot be reposted', (tester) async {
    fake
      ..on('GET /v1/feed/home', page([post('s1'), post('s2', visibility: 'private')]))
      ..on('POST /v1/feed/posts/s1/repost', {'reblogged': true, 'reblogs': 1});
    await home(tester);
    expect(find.text('Followers only'), findsOneWidget);
    check(tester.widget<IconButton>(find.ancestor(of: find.byTooltip("This post can't be reposted"),
      matching: find.byType(IconButton)).first).onPressed).isNull();
    await tester.tap(find.byTooltip('Repost'));
    await tester.pumpAndSettle();
    check(count(fake, 'POST /v1/feed/posts/s1/repost')).equals(0);
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    check(fake.lastBody('POST /v1/feed/posts/s1/repost')).deepEquals({'visibility': 'public'});
    expect(find.byTooltip('Undo repost'), findsOneWidget);
  });

  testWidgets('a content warning folds text and photos; photos carry their description', (tester) async {
    fake.on('GET /v1/feed/home', page([post('s1', text: 'Secret result', warning: 'unpublished', media: [
      {'id': 'm1', 'type': 'image', 'url': 'https://media.test/a.png', 'preview_url': '', 'description': 'A graph'}])]));
    await home(tester);
    expect(find.text('Content warning: unpublished'), findsOneWidget);
    expect(find.text('Secret result'), findsNothing);
    expect(find.bySemanticsLabel('Photo: A graph'), findsNothing);
    await tester.tap(find.text('Show post'));
    await tester.pumpAndSettle();
    expect(find.text('Secret result'), findsOneWidget);
    expect(find.bySemanticsLabel('Photo: A graph'), findsOneWidget);
  });

  testWidgets('own post: delete asks first and leaves the list; others offer report and block', (tester) async {
    fake
      ..on('GET /v1/feed/home', page([post('s1', text: 'Mine', mine: true), post('s2', text: 'Theirs')]))
      ..on('DELETE /v1/feed/posts/s1', {'deleted': true});
    await home(tester);
    await tester.tap(find.byTooltip('More').last);
    await tester.pumpAndSettle();
    expect(find.text('Report'), findsOneWidget);
    expect(find.text('Delete post'), findsNothing);
    await tester.tapAt(Offset.zero);
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('More').first);
    await tester.pumpAndSettle();
    expect(find.text('Report'), findsNothing);
    await tester.tap(find.text('Delete post'));
    await tester.pumpAndSettle();
    check(count(fake, 'DELETE /v1/feed/posts/s1')).equals(0);
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    expect(find.text('Mine'), findsNothing);
    expect(find.text('Theirs'), findsOneWidget);
  });

  testWidgets('more pages load on scroll; a failed page can be retried; an old cursor starts again', (tester) async {
    usePhone(tester);
    final first = [for (var i = 0; i < 12; i++) post('a$i', text: 'A$i')];
    fake.routes['GET /v1/feed/home'] = (r) => r.url.queryParameters['max_id'] == null ? page(first, next: 'c1')
      : throw const SocketException('offline');
    await home(tester);
    await tester.fling(find.byType(ListView), const Offset(0, -3000), 5000);
    await tester.pumpAndSettle();
    expect(find.text("Couldn't load more posts"), findsOneWidget);
    fake.routes['GET /v1/feed/home'] = (r) => r.url.queryParameters['max_id'] == 'c1'
      ? page([first.last, post('b1', text: 'B1')]) : page(first, next: 'c1');
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    await tester.drag(find.byType(ListView), const Offset(0, -600));
    await tester.pumpAndSettle();
    expect(find.text('B1'), findsOneWidget);
    expect(find.text('A11'), findsOneWidget); // the overlap is not shown twice
    expect(find.text("You're all caught up."), findsOneWidget);

    fake.routes['GET /v1/feed/home'] = (r) => r.url.queryParameters['max_id'] == null
      ? page([post('n1', text: 'New start')], next: count(fake, 'GET /v1/feed/home') > 5 ? null : 'old')
      : fail(410, {'code': 'cursor_expired'});
    await tester.pumpWidget(const SizedBox());
    await home(tester);
    await tester.tap(find.text('Load more posts'));
    await tester.pumpAndSettle();
    expect(find.text('New start'), findsOneWidget);
    expect(find.text("Couldn't load more posts"), findsNothing);
  });

  testWidgets('tabs: For you, Saved; opens on For you for members who chose it; offline can be retried', (tester) async {
    fake
      ..on('GET /v1/feed/preferences', {'home_default': 'for_you'})
      ..on('GET /v1/feed/home', page([]))
      ..on('GET /v1/feed/for-you', page([post('f1', text: 'Picked')]));
    await home(tester);
    expect(find.text('Picked'), findsOneWidget);
    fake.routes['GET /v1/feed/bookmarks'] = (_) => throw const SocketException('offline');
    await tester.tap(find.byKey(const Key('feed-tab-saved')));
    await tester.pumpAndSettle();
    expect(find.text('Picked'), findsNothing);
    expect(find.textContaining("Can't reach Agora."), findsOneWidget);
    fake.on('GET /v1/feed/bookmarks', page([]));
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.textContaining('No saved posts yet.'), findsOneWidget);
  });

  group('writing', () {
    late Future<List<PickedPhoto>> Function(int) original;
    setUp(() => original = pickPhotos);
    tearDown(() => pickPhotos = original);

    testWidgets('audience and warning are sent; the new post shows before the feed has it', (tester) async {
      fake
        ..on('GET /v1/feed/home', page([]))
        ..on('POST /v1/feed/posts', {'status_id': 's9', 'status': post('s9', text: 'Draft result', mine: true)});
      await home(tester);
      await tester.tap(find.byTooltip('New post'));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('compose-text')), 'Draft result');
      await tester.pump();
      await tapShown(tester, find.byKey(const Key('compose-audience')));
      await tester.tap(find.text('Followers only').last);
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('compose-warn')));
      await tester.enterText(find.byKey(const Key('compose-warning')), 'unpublished');
      await tester.tap(find.byKey(const Key('compose-send')));
      await tester.pumpAndSettle();
      check(fake.lastBody('POST /v1/feed/posts')).deepEquals({'text': 'Draft result', 'visibility': 'private',
        'spoiler_text': 'unpublished', 'sensitive': true});
      expect(find.text('Draft result'), findsOneWidget);
    });

    testWidgets('a reply starts at the audience of its post and cannot be wider; leaving asks first', (tester) async {
      fake.on('POST /v1/feed/posts/s1/replies', fail(409, 'Connect your feed again (Settings > Connect your feed).'));
      await tester.pumpWidget(screen(fake.services(), Builder(builder: (context) => TextButton(
        onPressed: () => writePost(context, replyTo: FeedStatus.fromJson(post('s1', visibility: 'private'))),
        child: const Text('open')))));
      await tester.tap(find.text('open'));
      await tester.pumpAndSettle();
      expect(find.text('Replying to Bob'), findsOneWidget);
      await tapShown(tester, find.byKey(const Key('compose-audience')));
      expect(find.text('Public'), findsNothing);
      await tester.tap(find.text('Followers only').last);
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('compose-text')), 'Agreed');
      await tester.pump();
      await tester.tap(find.byKey(const Key('compose-send')));
      await tester.pumpAndSettle();
      expect(find.text('Your feed is not connected. Open Home to connect it, then try again.'), findsOneWidget);
      expect(find.text('Agreed'), findsOneWidget);
      await tester.tap(find.byType(CloseButton));
      await tester.pumpAndSettle();
      expect(find.text('Discard this reply?'), findsOneWidget);
      await tester.tap(find.text('Keep writing'));
      await tester.pumpAndSettle();
      expect(find.text('Agreed'), findsOneWidget);
    });

    testWidgets('photos: type checked, description required, an uploaded photo is not sent twice', (tester) async {
      fake
        ..on('POST /v1/feed/media', {'id': 'm1'})
        ..on('POST /v1/feed/posts', fail(500, 'x'));
      pickPhotos = (_) async => [(name: 'a.png', bytes: png), (name: 'b.heic', bytes: Uint8List.fromList([1, 2, 3]))];
      await tester.pumpWidget(screen(fake.services(), const ComposePostScreen()));
      await tester.pumpAndSettle();
      await tester.runAsync(() async { // the phone tries to read the second one
        await tapShown(tester, find.byKey(const Key('compose-photo')));
        for (var i = 0; i < 50 && find.textContaining('Only JPEG').evaluate().isEmpty; i++) {
          await Future<void>.delayed(const Duration(milliseconds: 20));
          await tester.pump();
        }
      });
      await tester.pumpAndSettle();
      expect(find.text('Only JPEG, PNG, WebP or GIF photos can be attached.'), findsOneWidget);
      await tester.tap(find.byKey(const Key('compose-send')));
      await tester.pumpAndSettle();
      expect(find.text('Every photo needs a description before you can post.'), findsOneWidget);
      check(count(fake, 'POST /v1/feed/media')).equals(0);
      await tester.enterText(find.byKey(const Key('photo-alt-0')), 'A graph');
      for (var i = 0; i < 2; i++) {
        await tester.tap(find.byKey(const Key('compose-send')));
        await tester.pumpAndSettle();
      }
      check(count(fake, 'POST /v1/feed/media')).equals(1);
      final sent = fake.last('POST /v1/feed/media');
      check(sent.headers['content-type']!).startsWith('multipart/form-data');
      check(sent.headers['Authorization']).equals('Bearer dev:alice');
      check(latin1.decode(sent.bodyBytes)).contains('A graph');
      check(fake.lastBody('POST /v1/feed/posts')['media_ids']).isA<List<Object?>>().deepEquals(['m1']);
    });
  });

  test('replies read in order, each under what it answers; a reply to a hidden one is kept', () {
    FeedStatus s(String id, String? to) => FeedStatus.fromJson(post(id, replyTo: to));
    final order = threadOrder('r', [s('a', 'r'), s('b', 'r'), s('a1', 'a'), s('x', 'gone')]);
    check([for (final (p, d) in order) '${p.id}$d']).deepEquals(['a0', 'a11', 'b0', 'x0']);
  });

  test('a very deep conversation, or one that goes in a circle, is still shown (pen test 60)', () {
    FeedStatus s(String id, String? to) => FeedStatus.fromJson(post(id, replyTo: to));
    const n = 20000;
    final deep = threadOrder('r', [s('0', 'r'), for (var i = 1; i < n; i++) s('$i', '${i - 1}')]);
    check(deep).length.equals(n);
    check(deep.last.$2).equals(n - 1);
    check(threadOrder('r', [s('a', 'b'), s('b', 'a'), s('c', 'r')]).map((e) => e.$1.id)).contains('c');
  });

  testWidgets('conversation: above, below, how many are not shown, and replying reloads', (tester) async {
    fake
      ..on('GET /v1/feed/posts/s1', {'status': post('s1', text: 'Main', warning: 'cw', replies: 3),
        'ancestors': [post('p0', text: 'Before')], 'descendants': [post('r1', text: 'Answer', replyTo: 's1')]})
      ..on('POST /v1/feed/posts/s1/replies', {'status_id': 'r2'});
    await tester.pumpWidget(screen(fake.services(), const PostThreadScreen(postId: 's1')));
    await tester.pumpAndSettle();
    for (final t in ['Before', 'Main', 'Answer']) {
      await tester.scrollUntilVisible(find.text(t), 100, scrollable: find.byType(Scrollable).first);
    }
    await tester.scrollUntilVisible(find.textContaining('Not shown here (2)'), 100,
      scrollable: find.byType(Scrollable).first);
    await tester.tap(find.byKey(const Key('thread-reply')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('compose-text')), 'Thanks');
    await tester.pump();
    await tester.tap(find.byKey(const Key('compose-send')));
    await tester.pumpAndSettle();
    check(count(fake, 'GET /v1/feed/posts/s1')).equals(2);
  });

  testWidgets("a member's posts: muted and empty say so", (tester) async {
    fake.on('GET /v1/feed/users/u2/posts', {...page([]), 'muted': true});
    await tester.pumpWidget(screen(fake.services(), const MemberPostsScreen(userId: 'u2', name: 'Bob')));
    await tester.pumpAndSettle();
    expect(find.textContaining('You muted Bob'), findsOneWidget);
  });

  testWidgets('settings: saves a switch, keeps it when refused, forgets notes after asking', (tester) async {
    Map<String, Object?> prefs({bool suggest = false, int liked = 3}) => {'home_default': 'following', 'personalize': true,
      'learn_from_activity': false, 'recommendable': suggest, 'recommendable_locked': false, 'ranker': 'personal',
      'signals': {'less': 0, 'more': 0, 'liked': liked, 'saved': 0}};
    fake
      ..on('GET /v1/feed/preferences', prefs())
      ..on('PUT /v1/feed/preferences', fail(500, 'x'))
      ..on('DELETE /v1/feed/signals', {'deleted': 3});
    await tester.pumpWidget(screen(fake.services(), const FeedSettingsScreen()));
    await tester.pumpAndSettle();
    bool on() => tester.widget<SwitchListTile>(find.byKey(const Key('feed-recommendable'))).value;
    await tapShown(tester, find.byKey(const Key('feed-recommendable')));
    check(on()).isFalse();
    expect(find.textContaining("Couldn't save."), findsOneWidget);
    fake.on('PUT /v1/feed/preferences', prefs(suggest: true));
    await tapShown(tester, find.byKey(const Key('feed-recommendable')));
    check(fake.lastBody('PUT /v1/feed/preferences')).deepEquals({'recommendable': true});
    check(on()).isTrue();
    fake.on('GET /v1/feed/preferences', prefs(suggest: true, liked: 0));
    await tester.pump(const Duration(seconds: 6)); // the error line has gone
    await tester.pumpAndSettle();
    await tapShown(tester, find.byKey(const Key('feed-forget')));
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    expect(find.textContaining('feedback: 0'), findsOneWidget);
  });

  testWidgets('large text fits on a small phone', (tester) async {
    final busy = post('s1', warning: 'a long warning about unpublished results', visibility: 'unlisted', replies: 12,
      media: [{'id': 'm', 'type': 'video', 'url': 'https://media.test/v', 'description': 'A long description'}]);
    fake
      ..on('GET /v1/feed/home', page([busy]))
      ..on('GET /v1/feed/preferences', {'ranker': 'personal'})
      ..on('GET /v1/feed/posts/s1', {'status': busy, 'ancestors': <Object>[], 'descendants': [post('r', replyTo: 's1')]});
    final s = fake.services();
    pickPhotos = (_) async => [(name: 'a.png', bytes: png)];
    await checkLargeText(tester, s, const HomeFeedScreen());
    await checkLargeText(tester, s, const PostThreadScreen(postId: 's1'));
    await checkLargeText(tester, s, const FeedSettingsScreen());
    await checkLargeText(tester, s, ComposePostScreen(replyTo: FeedStatus.fromJson(busy)));
  });
}
