import 'package:checks/checks.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_checks/flutter_checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/chat/chat_host.dart';
import 'package:zulip/agora/chat/chat_people.dart';
import 'package:zulip/agora/screens/about.dart';
import 'package:zulip/agora/screens/settings.dart';
import 'package:zulip/agora/services.dart';
import 'package:zulip/agora/shell.dart';
import 'package:zulip/agora/theme.dart';
import 'package:zulip/api/model/model.dart';
import 'package:zulip/model/narrow.dart';
import 'package:zulip/model/store.dart';
import 'package:zulip/widgets/app.dart';
import 'package:zulip/widgets/home.dart';
import 'package:zulip/widgets/icons.dart';
import 'package:zulip/widgets/inbox.dart';
import 'package:zulip/widgets/message_list.dart';
import 'package:zulip/widgets/profile.dart';
import 'package:zulip/widgets/recent_dm_conversations.dart';
import 'package:zulip/widgets/subscription_list.dart';

import '../api/fake_api.dart';
import '../example_data.dart' as eg;
import '../model/binding.dart';
import '../model/test_store.dart';
import '../test_images.dart';
import '../widgets/test_app.dart';
import 'fake_http.dart';

const _helper = 9; // Agora's own account in private chats
final _ann = eg.user(userId: 11, fullName: 'Ann Lee');
final _bot = eg.user(userId: 12, fullName: 'Group Assistant', isBot: true);
final _channel = eg.stream(streamId: 42, name: 'reading');

Map<String, Object?> _dm(List<int> ids, List<String> users, String title) =>
  {'conversation_id': 'dm:${ids.join(',')}', 'kind': 'dm', 'title': title, 'user_ids': users};
Map<String, Object?> _group(int channel, String id) =>
  {'conversation_id': '$channel', 'kind': 'group', 'title': id, 'group_id': id, 'user_ids': <String>[]};
Map<String, Object?> _member(String id, String name, {bool agent = false}) =>
  {'user_id': id, 'display_name': name, 'role': 'member', 'is_agent': agent};

FakeBackend _backend({List<Object?> chats = const [], List<Object?> members = const []}) => FakeBackend()
  ..on('GET /v1/chat/conversations', {'conversations': chats})
  ..on('GET /v1/account/me', {'user_id': 'u_me', 'age_checked': true})
  ..on('GET /v1/groups/g1/members', members)
  ..on('POST /v1/moderation/blocks/u_ann', <String, Object?>{})
  ..on('POST /v1/moderation/reports', <String, Object?>{});

/// The chat app inside Agora: [AgoraChatHost] around the chat app's own widget tree.
Future<void> _pump(WidgetTester tester, FakeBackend fake, Widget page, {List<Message> messages = const [],
    List<Message> unread = const []}) async {
  addTearDown(testBinding.reset);
  await testBinding.globalStore.add(eg.selfAccount, eg.initialSnapshot(realmUsers: [eg.selfUser, _ann, _bot],
    streams: [_channel], subscriptions: [eg.subscription(_channel)],
    realmModerationRequestChannelId: 1));
  final PerAccountStore store = await testBinding.globalStore.perAccount(eg.selfAccount.id);
  await store.addMessages(unread);
  if (page is MessageListPage) {
    (store.connection as FakeApiConnection).prepare(json: eg.newestGetMessagesResult(
      foundOldest: true, messages: messages).toJson());
    store.setServerEmojiData(eg.serverEmojiDataPopular);
  }
  await tester.pumpWidget(AgoraScope(services: fake.services(),
    child: MaterialApp(theme: AgoraBrand.theme(Brightness.dark),
      home: Scaffold(body: AgoraChatHost(child: TestZulipApp(accountId: eg.selfAccount.id, child: page))))));
  await tester.pumpAndSettle();
}

Future<void> _openMessageMenu(WidgetTester tester, String text) async {
  await tester.longPress(find.textContaining(text, findRichText: true).last, warnIfMissed: false);
  await tester.pump(const Duration(milliseconds: 500));
  await tester.pumpAndSettle();
}

void main() {
  TestZulipBinding.ensureInitialized();
  MessageListPage.debugEnableMarkReadOnScroll = false;

  Finder tabs(SemanticsRole role) =>
    find.byWidgetPredicate((w) => w is Semantics && w.properties.role == role);

  group('one navigation bar', () {
    testWidgets('the chat home has tabs on top and no bar of its own', (tester) async {
      await _pump(tester, _backend(), const HomePage());
      final scaffold = tester.widget<Scaffold>(find.descendant(of: find.byType(HomePage),
        matching: find.byType(Scaffold)));
      check(scaffold.bottomNavigationBar).isNull();
      expect(find.text('Chats'), findsOneWidget);
      check(tabs(SemanticsRole.tabBar)).findsOne();
      check(tabs(SemanticsRole.tab)).findsExactly(3);

      check(find.byType(InboxPageBody)).findsOne();
      await tester.tap(find.text('Channels'));
      await tester.pump();
      check(find.byType(SubscriptionListPageBody)).findsOne();
      check(find.byType(InboxPageBody)).findsNothing(); // offstage
      await tester.tap(find.text('DMs'));
      await tester.pump();
      check(find.byType(RecentDmConversationsPageBody)).findsOne();
    });

    testWidgets('all the old bar and its menu offered is still there', (tester) async {
      prepareBoringImageHttpClient();
      await _pump(tester, _backend(), const HomePage());
      expect(find.byTooltip('Search'), findsOneWidget);
      expect(find.byTooltip('Combined feed'), findsOneWidget);
      await tester.tap(find.byIcon(ZulipIcons.menu));
      await tester.pumpAndSettle();
      for (final item in ['Search', 'Inbox', 'Mentions', 'Starred messages', 'Combined feed', 'Channels',
          'Direct messages', 'My profile', 'Settings', 'About Agora']) {
        check(because: item, find.widgetWithText(TextButton, item)).findsOne();
      }
      // About is Agora's.
      await tester.ensureVisible(find.widgetWithText(TextButton, 'About Agora'));
      await tester.tap(find.widgetWithText(TextButton, 'About Agora'));
      await tester.pumpAndSettle();
      check(find.byType(AboutAgoraScreen)).findsOne();
      debugNetworkImageHttpClientProvider = null;
    });

    testWidgets('in the whole app only Agora\'s bar is at the bottom', (tester) async {
      addTearDown(testBinding.reset);
      await testBinding.globalStore.add(eg.selfAccount, eg.initialSnapshot());
      await tester.pumpWidget(AgoraScope(services: _backend().services(),
        child: MaterialApp(home: AgoraShell(initialTab: AgoraTab.chats, chats: AgoraChatHost(
          child: TestZulipApp(accountId: eg.selfAccount.id, child: const HomePage()))))));
      await tester.pumpAndSettle();
      check(find.byType(NavigationBar)).findsOne();
      final bars = [for (final s in tester.widgetList<Scaffold>(find.byType(Scaffold)))
        if (s.bottomNavigationBar != null) s];
      check(bars).length.equals(1);
    });

    testWidgets('large text on a small phone fits', (tester) async {
      tester.view.physicalSize = const Size(320, 640);
      tester.view.devicePixelRatio = 1;
      tester.platformDispatcher.textScaleFactorTestValue = 2;
      addTearDown(tester.view.reset);
      addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
      await _pump(tester, _backend(), const HomePage(), // an overflow fails the test
        unread: [eg.streamMessage(stream: _channel, sender: _ann)]);
      expect(find.text('Channels'), findsOneWidget);
    });
  });

  group('members only ever see Agora', () {
    testWidgets('the menu header leads to Agora settings, not a list of chat accounts', (tester) async {
      prepareBoringImageHttpClient();
      await _pump(tester, _backend(), const HomePage());
      await tester.tap(find.byIcon(ZulipIcons.menu));
      await tester.pumpAndSettle();
      expect(find.byTooltip('Switch account'), findsNothing);
      await tester.tap(find.byTooltip('Account settings'));
      await tester.pumpAndSettle();
      check(find.byType(SettingsScreen)).findsOne();
      check(find.byType(ChooseAccountPage)).findsNothing();
      debugNetworkImageHttpClientProvider = null;
    });

    testWidgets('no list of accounts and no server to log in to', (tester) async {
      await _pump(tester, _backend(), const ChooseAccountPage());
      expect(find.byKey(const Key('chats-reopen')), findsOneWidget);
      expect(find.text('Add an account'), findsNothing);
      expect(find.textContaining('chat.example'), findsNothing);
    });

    testWidgets('the engine\'s own emoji is not offered', (tester) async {
      await _pump(tester, _backend(), const SizedBox());
      final store = await testBinding.globalStore.perAccount(eg.selfAccount.id);
      store.setServerEmojiData(eg.serverEmojiDataPopular);
      check(store.allEmojiCandidates().map((c) => c.emojiName)).not((it) => it.contains('zulip'));
    });
  });

  group('report and block from a message', () {
    testWidgets('someone else\'s message in a group', (tester) async {
      final m = eg.streamMessage(stream: _channel, sender: _ann, content: '<p>buy now</p>');
      final fake = _backend(chats: [_group(42, 'g1')],
        members: [_member('u_me', 'Me'), _member('u_ann', 'Ann Lee')]);
      await _pump(tester, fake, MessageListPage(initNarrow: ChannelNarrow(42)), messages: [m]);

      await _openMessageMenu(tester, 'buy now');
      await tester.ensureVisible(find.text('Block Ann Lee'));
      await tester.tap(find.text('Block Ann Lee'));
      await tester.pumpAndSettle();
      expect(find.text('Block Ann Lee?'), findsOneWidget);
      check(fake.requests.where((r) => r.method == 'POST')).isEmpty(); // asks first
      await tester.tap(find.widgetWithText(FilledButton, 'Block'));
      await tester.pumpAndSettle();
      fake.last('POST /v1/moderation/blocks/u_ann');

      await _openMessageMenu(tester, 'buy now');
      check(find.text('Report message')).findsOne(); // Agora's; never the chat server's own as well
      await tester.ensureVisible(find.text('Report message'));
      await tester.tap(find.text('Report message'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Send report'));
      await tester.pumpAndSettle();
      check(fake.lastBody('POST /v1/moderation/reports')).deepEquals({'kind': 'chat_message', 'target_id': '${m.id}',
        'target_user_id': 'u_ann', 'reason': 'spam', 'details': ''});
    });

    testWidgets('a report is sent even when the sender cannot be looked up', (tester) async {
      final m = eg.streamMessage(stream: _channel, sender: _ann, content: '<p>buy now</p>');
      final fake = _backend()..on('GET /v1/chat/conversations', http.Response('{}', 500));
      await _pump(tester, fake, MessageListPage(initNarrow: ChannelNarrow(42)), messages: [m]);
      await _openMessageMenu(tester, 'buy now');
      await tester.ensureVisible(find.text('Report message'));
      await tester.tap(find.text('Report message'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Send report'));
      await tester.pumpAndSettle();
      check(fake.lastBody('POST /v1/moderation/reports'))['target_id'].equals('${m.id}');
      expect(find.text('Report sent to moderators'), findsOneWidget);
    });

    testWidgets('an AI agent can be reported, one\'s own message neither', (tester) async {
      await _pump(tester, _backend(), MessageListPage(initNarrow: ChannelNarrow(42)), messages: [
        eg.streamMessage(stream: _channel, sender: _bot, content: '<p>from the bot</p>'),
        eg.streamMessage(stream: _channel, sender: eg.selfUser, content: '<p>from me</p>'),
      ]);
      await _openMessageMenu(tester, 'from the bot');
      expect(find.text('Report message'), findsOneWidget);
      expect(find.textContaining('Block '), findsNothing);
      await tester.tapAt(const Offset(10, 10));
      await tester.pumpAndSettle();
      await _openMessageMenu(tester, 'from me');
      expect(find.text('Copy message text'), findsOneWidget);
      expect(find.text('Report message'), findsNothing);
      expect(find.textContaining('Block '), findsNothing);
    });
  });

  group('report and block from a profile in the chat app', () {
    Future<void> tapOnProfile(WidgetTester tester, String label) async {
      final button = find.widgetWithText(TextButton, label);
      await tester.scrollUntilVisible(button, 200, scrollable: find.byType(Scrollable).first);
      await tester.tap(button);
      await tester.pumpAndSettle();
    }

    testWidgets('someone from a private chat', (tester) async {
      final fake = _backend(chats: [_dm([_helper, 11, eg.selfUser.userId], ['u_ann'], 'Ann Lee')]);
      await _pump(tester, fake, ProfilePage(userId: _ann.userId));
      await tapOnProfile(tester, 'Block');
      await tester.tap(find.widgetWithText(FilledButton, 'Block'));
      await tester.pumpAndSettle();
      fake.last('POST /v1/moderation/blocks/u_ann');

      await tapOnProfile(tester, 'Report');
      await tester.tap(find.text('Send report'));
      await tester.pumpAndSettle();
      check(fake.lastBody('POST /v1/moderation/reports'))..['kind'].equals('user')..['target_id'].equals('u_ann');
    });

    testWidgets('someone Agora cannot place: says so and offers the search', (tester) async {
      final fake = _backend();
      await _pump(tester, fake, ProfilePage(userId: _ann.userId));
      await tapOnProfile(tester, 'Block');
      expect(find.text("Couldn't find Ann Lee in Agora"), findsOneWidget);
      check(fake.requests.where((r) => r.method == 'POST')).isEmpty();
      expect(find.widgetWithText(FilledButton, 'Search'), findsOneWidget);
    });

    testWidgets('nothing of it on one\'s own profile', (tester) async {
      await _pump(tester, _backend(), ProfilePage(userId: eg.selfUser.userId));
      expect(find.widgetWithText(TextButton, 'Block'), findsNothing);
      expect(find.widgetWithText(TextButton, 'Report'), findsNothing);
    });
  });

  group('findChatPerson', () {
    Future<ChatPersonSearch> find(FakeBackend fake, {int? channelId}) =>
      findChatPerson(fake.services().agora, chatUserId: 11, name: 'Ann Lee', channelId: channelId);

    test('a private chat of two needs no name', () async {
      final r = await find(_backend(chats: [_dm([5, 11], ['u_ann'], 'Ann (new name)')]));
      check(r.match).equals((userId: 'u_ann', name: 'Ann Lee'));
    });

    test('with a third account in it, another name is not taken for them', () async {
      final r = await find(_backend(chats: [_dm([5, 9, 11], ['u_bob'], 'Bob')]));
      check(r.match).isNull();
      check(r.others).isEmpty();
    });

    test('a name twice in the group, or nowhere, is asked about; AI agents and oneself are not offered', () async {
      final twice = await find(channelId: 42, _backend(chats: [_group(42, 'g1')], members: [
        _member('u_ann', 'Ann Lee'), _member('u_ann2', 'Ann Lee'), _member('u_bob', 'Bob')]));
      check(twice.match).isNull();
      check(twice.others.map((p) => p.userId)).deepEquals(['u_ann', 'u_ann2']);

      final renamed = await find(channelId: 42, _backend(chats: [_group(42, 'g1')], members: [
        _member('u_me', 'Me'), _member('u_ann', 'Ann Smith'), _member('u_bot', 'Ann Lee', agent: true)]));
      check(renamed.match).isNull();
      check(renamed.others.map((p) => p.userId)).deepEquals(['u_ann']);
    });

    test('without a channel, one group that cannot be read does not hide the others', () async {
      final r = await find(_backend(chats: [_group(41, 'gone'), _group(42, 'g1')],
        members: [_member('u_ann', 'Ann Lee')]));
      check(r.match?.userId).equals('u_ann');
    });
  });
}
