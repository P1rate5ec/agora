import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/api/agora_models.dart';
import 'package:zulip/agora/chat/open_chat.dart';
import 'package:zulip/agora/features/cold_read.dart';
import 'package:zulip/agora/features/launch_features.dart';
import 'package:zulip/agora/features/vault_screen.dart';
import 'package:zulip/agora/links.dart';
import 'package:zulip/agora/push/push.dart';
import 'package:zulip/agora/screens/groups.dart';
import 'package:zulip/agora/screens/notifications.dart';
import 'package:zulip/agora/screens/requests.dart';
import 'package:zulip/agora/screens/settings.dart';
import 'package:zulip/agora/shell.dart';
import 'package:zulip/agora/services.dart';

import 'fake_http.dart';
import 'screen_helpers.dart';

AgoraNotification note(String kind, Map<String, Object?> data, {String source = 'agora'}) =>
  AgoraNotification(id: 'n1', kind: kind, data: data, source: source);

int tab(WidgetTester tester) => tester.widget<NavigationBar>(find.byType(NavigationBar)).selectedIndex;

void main() {
  test('without a screen here, the page the server names opens; never another site', () {
    check(linkFor(note('labrefs.asked', {'link': '/references?tab=asked'}))!.webPath).equals('/references?tab=asked');
    // Without a usable address a tool that lives on the website opens its own page, and only while it is on.
    for (final link in [null, '//evil.example', 'https://evil.example', '/\\evil.example']) {
      check(linkFor(note('labrefs.asked', {'link': ?link}))!)
        ..has((l) => l.webPath, 'page').equals('/references')
        ..has((l) => l.feature, 'feature').equals('labrefs');
      check(linkFor(note('newthing.happened', {'link': ?link}))).isNull();
    }
    check(linkFor(note('newthing.happened', {'link': '/new?a=1'}))!.webPath).equals('/new?a=1');
  });

  test('what each notification opens', () {
    final chat = linkFor(note('chat.message', {'conversation_id': 'dm:1,2', 'topic': '', 'message_id': 9},
      source: 'chat'))!;
    check(chat.conversationId).equals('dm:1,2');
    check(chat.topic).isNull();
    check(chat.messageId).equals(9);
    check(linkFor(note('chat.message', {'channel_id': 42, 'topic': 'priors'}, source: 'chat'))!)
      ..has((l) => l.conversationId, 'id').equals('42')
      ..has((l) => l.topic, 'topic').equals('priors');
    check(linkFor(note('chat.message', {}, source: 'chat'))!.tab).equals(AgoraTab.chats);
    String? name(AppLink? l) => l?.screen?.call().runtimeType.toString() ?? l?.tab?.name;
    for (final (kind, data, want) in [
      ('connect_request', <String, Object?>{'request_id': 'r'}, 'RequestsPage'),
      ('group_invite', {'group_id': 'g'}, 'GroupsScreen'),
      ('group_join_request', {'group_id': 'g'}, 'JoinRequestsScreen'),
      ('group_join_approved', {'group_id': 'g'}, 'GroupDetailScreen'),
      ('questions.answer', {'question_id': 'q'}, 'QuestionDetailScreen'),
      ('questions.community', {'slug': 'c'}, 'questions'),
      ('support.reply', {'ticket_id': 't'}, 'TicketScreen'),
      ('security.new_login', <String, Object?>{}, 'SecurityScreen'),
      ('moderation.warning', {'action_id': 'a'}, 'SafetyScreen'),
      ('system.test', <String, Object?>{}, null),
      ('missingpiece.ping', {'request_id': 'm'}, 'PieceRequestScreen'),
      ('missingpiece.followup', {'request_id': 'm'}, 'PieceRequestScreen'),
      ('missingpiece.connect', {'request_id': 'm'}, 'FilteredRequestsScreen'),
      ('missingpiece.invited', {'request_id': 'm', 'group_id': 'g'}, 'GroupDetailScreen'),
      ('missingpiece.team_invite', {'invite_id': 'i'}, 'MissingPieceScreen'),
      ('missingpiece.team_ask', {'ask_id': 'a', 'opportunity_id': 'o'}, 'MissingPieceScreen'),
      ('missingpiece.team_interest', {'ask_id': 'a', 'opportunity_id': 'o'}, 'MissingPieceScreen'),
      ('secondopinion.answered', {'escalation_id': 'o'}, 'OpinionScreen'),
      ('frontdesk.question', {'desk_id': 'd', 'question_id': 'q'}, 'DeskQuestionScreen'),
      ('frontdesk.question', {'desk_id': 'd', 'digest': true}, 'DeskScreen'),
      ('frontdesk.helper', {'desk_id': 'd'}, 'FrontDeskScreen'),
      ('frontdesk.answer', {'desk_id': 'd', 'question_id': 'q'}, 'FrontDeskScreen'),
      ('coldread.invited', <String, Object?>{}, 'ColdReadScreen'),
      ('coldread.reading', {'submission_id': 's'}, 'SubmissionScreen'),
      ('club_session_reminder', {'club_id': 'c', 'session_id': 's'}, 'ClubScreen'),
      ('datafinder.request', {'group_id': 'g'}, 'DataFinderScreen'),
      ('vault.shared', {'share_id': 's'}, 'VaultScreen'),
      ('vault.contact_key_changed', {'user_id': 'u'}, 'VaultScreen'),
      ('vault.recovery_request', {'request_id': 'r'}, 'VaultRecoveryPage'),
      ('vault.recovery_contact', <String, Object?>{}, 'VaultRecoveryPage'),
      ('security.vault_recovery_started', <String, Object?>{}, 'VaultRecoveryPage'),
      ('security.vault_recovery_contact_key_changed', <String, Object?>{}, 'VaultRecoveryPage'),
      ('security.vault_key_changed', <String, Object?>{}, 'SecurityScreen'),
      ('datafinder.revealed', {'group_id': 'g'}, 'DataFinderScreen'),
    ]) {
      check(because: kind, name(linkFor(note(kind, data)))).equals(want);
    }
    final shared = linkFor(note('vault.shared', {}))!;
    check((shared.screen!() as VaultScreen).initialTab).equals(VaultScreen.sharedTab);
    for (final kind in ['vault.shared', 'vault.recovery_request', 'security.vault_recovery_started']) {
      check(because: kind, linkFor(note(kind, {}))!.feature).equals(Feature.vault); // opens nothing while it is off
    }
    check(name(linkFor(note('feed.reply', {}, source: 'feed')))).equals('home');
    check(name(linkFor(note('feed.mention', {'status_id': 's1'}, source: 'feed')))).equals('PostThreadScreen');
  });

  group('shell', () {
    late FakeBackend fake;
    late AgoraServices s;

    Future<void> open(WidgetTester tester) async {
      fake = FakeBackend()
        ..on('GET /v1/feed/home', {'items': <Object>[], 'feed_linked': true})
        ..on('GET /v1/notifications', {'items': <Object>[], 'unread_count': 0})
        ..on('GET /api/v1/notifications', <Object>[]);
      s = fake.services();
      await tester.pumpWidget(screen(s, const AgoraShell(chats: Text('chats-placeholder'))));
      await tester.pumpAndSettle();
    }

    testWidgets('a tapped chat push opens that chat, from anywhere in the app', (tester) async {
      await open(tester);
      await tester.tap(find.byTooltip('Settings'));
      await tester.pumpAndSettle();
      expect(find.byType(SettingsScreen), findsOneWidget);
      fake.on('POST /v1/notifications/n1/read', {'id': 'n1', 'kind': 'chat.message', 'source': 'chat', 'read': true,
        'data': {'conversation_id': 'dm:1,2', 'message_id': '77'}});
      s.push.lastTap.value = const PushTap(kind: 'chat.message', itemId: 'n1');
      await tester.pumpAndSettle();
      expect(find.byType(SettingsScreen), findsNothing);
      check(tab(tester)).equals(AgoraTab.chats.index);
      check(fake.chat.opened).deepEquals([('dm:1,2', null, 77)]);
    });

    testWidgets('a tapped request push opens Requests; a failed lookup still shows its tab', (tester) async {
      await open(tester);
      fake.on('POST /v1/notifications/n2/read', {'id': 'n2', 'kind': 'connect_request', 'data': {'request_id': 'r'}});
      s.push.lastTap.value = const PushTap(kind: 'connect_request', itemId: 'n2');
      await tester.pumpAndSettle();
      expect(find.byType(RequestsPage), findsOneWidget);
      fake.routes['POST /v1/notifications/n3/read'] = (_) => http.Response('{}', 500);
      s.push.lastTap.value = const PushTap(kind: 'chat.message', itemId: 'n3');
      await tester.pumpAndSettle();
      expect(find.byType(RequestsPage), findsNothing);
      check(tab(tester)).equals(AgoraTab.chats.index);
    });

    testWidgets('a chat the chat app opened itself is brought to the front', (tester) async {
      await open(tester);
      await tester.tap(find.byTooltip('Settings'));
      await tester.pumpAndSettle();
      ChatOpenedObserver.opened.value++;
      await tester.pump();
      await tester.pumpAndSettle();
      check(tab(tester)).equals(AgoraTab.chats.index);
      expect(find.byType(SettingsScreen), findsNothing);
    });
  });

  testWidgets('a tool that is off opens nothing; once it is on, its screen opens', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/features', {'modules': {'profile': 'core'}})
      ..on('GET /api/v1/notifications', <Object>[])
      ..on('GET /v1/notifications', {'unread_count': 0, 'items': [{'id': 'n1', 'kind': 'coldread.invited',
        'title': 'An abstract for you', 'source': 'agora', 'read': true, 'data': <String, Object?>{}}]});
    await tester.pumpWidget(screen(fake.services(), const Scaffold(body: NotificationsScreen())));
    await tester.pumpAndSettle();
    await tester.tap(find.text('An abstract for you'));
    await tester.pumpAndSettle();
    expect(find.text("This isn't available right now."), findsOneWidget);
    expect(find.byType(ColdReadScreen), findsNothing);
    fake.on('GET /v1/features', {'modules': {'profile': 'core', 'coldread': 'ga'}});
    await tester.tap(find.text('An abstract for you'));
    await tester.pumpAndSettle();
    expect(find.byType(ColdReadScreen), findsOneWidget);
  });

  testWidgets('an alert opens what it is about even when marking it read fails', (tester) async {
    final fake = FakeBackend()
      ..on('GET /api/v1/notifications', <Object>[])
      ..on('GET /v1/notifications', {'unread_count': 2, 'items': [
        {'id': 'n1', 'kind': 'chat.message', 'title': 'Ben', 'source': 'chat', 'read': false,
          'data': {'channel_id': '42', 'topic': 'priors', 'message_id': 5}},
        {'id': 'n2', 'kind': 'group_join_approved', 'title': 'You are in', 'source': 'agora', 'read': true,
          'data': {'group_id': 'g1'}}]})
      ..routes['POST /v1/notifications/n1/read'] = ((_) => http.Response('{}', 500));
    final s = fake.services();
    await tester.pumpWidget(screen(s, const Scaffold(body: NotificationsScreen())));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Ben'));
    await tester.pumpAndSettle();
    check(s.push.lastTap.value!)
      ..has((t) => t.conversationId, 'chat').equals('42')
      ..has((t) => t.topic, 'topic').equals('priors')
      ..has((t) => t.messageId, 'message').equals(5);
    await tester.tap(find.text('You are in'));
    await tester.pumpAndSettle();
    expect(find.byType(GroupDetailScreen), findsOneWidget);
  });
}
