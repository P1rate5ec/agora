import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/chat/chats_tab.dart';
import 'package:zulip/agora/services.dart';

import '../model/binding.dart';
import 'fake_http.dart';

/// The Chats tab opens signed in with the Agora account: the chat engine's own "Choose account" /
/// log-in screens are never shown (the founder, 2026-12-18).
void main() {
  TestZulipBinding.ensureInitialized();

  Future<FakeBackend> pump(WidgetTester tester, FakeBackend fake) async {
    await tester.pumpWidget(AgoraScope(services: fake.services(),
      child: const MaterialApp(home: AgoraChatsTab(chats: Text('CHAT APP')))));
    await tester.pumpAndSettle();
    return fake;
  }

  testWidgets('with the chat account on the phone, the chat app opens straight away', (tester) async {
    final fake = await pump(tester, FakeBackend());
    expect(find.text('CHAT APP'), findsOneWidget);
    check(fake.requests).isEmpty();
  });

  testWidgets('without it, Agora hands over the member\'s chat account, then the chat app opens', (tester) async {
    final fake = FakeBackend()..on('POST /v1/chat/session', {
      'realm_url': 'https://chat.example.org', 'email': 'user7@chat.test', 'user_id': 7, 'api_key': 'KEY'});
    fake.chat.connected = false;
    await pump(tester, fake);
    expect(find.text('CHAT APP'), findsOneWidget);
    final added = fake.chat.added.single;
    check(added.realmUrl).equals(Uri.parse('https://chat.example.org'));
    check(added.userId).equals(7);
    check(added.apiKey).equals('KEY');
  });

  testWidgets('a chat account still being set up says so, and Try again opens it later', (tester) async {
    final fake = FakeBackend()..on('POST /v1/chat/session', http.Response(
      '{"detail":"Your chats are still being set up. Try again in a minute."}', 409));
    fake.chat.connected = false;
    await pump(tester, fake);
    expect(find.text("Couldn't open your chats"), findsOneWidget);
    expect(find.text('Your chats are still being set up. Try again in a minute.'), findsOneWidget);
    expect(find.text('CHAT APP'), findsNothing);
    fake.on('POST /v1/chat/session', {
      'realm_url': 'https://chat.example.org', 'email': 'e', 'user_id': 7, 'api_key': 'KEY'});
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.text('CHAT APP'), findsOneWidget);
  });

  const session = {'realm_url': 'https://chat.example.org', 'email': 'e', 'user_id': 7, 'api_key': 'NEW'};

  testWidgets('a chat key that stops working is replaced by itself; refused again at once, it says so', (tester) async {
    final fake = await pump(tester, FakeBackend()..on('POST /v1/chat/session', session));
    check(fake.chat.added).isEmpty();
    fake.chat.connected = false;
    fake.chat.lost.value++;
    await tester.pumpAndSettle();
    expect(find.text('CHAT APP'), findsOneWidget);
    check(fake.chat.added.single.apiKey).equals('NEW');

    fake.chat.connected = false;
    fake.chat.lost.value++;
    await tester.pumpAndSettle();
    expect(find.text("Couldn't open your chats"), findsOneWidget);
    check(fake.chat.added.length).equals(1);
  });

  testWidgets('after signing in by hand the chat key is fetched again; offline, the one on the phone is used', (tester) async {
    final fake = FakeBackend()..on('POST /v1/chat/session', http.Response('{}', 502));
    final services = fake.services();
    services.tokens.signIns++;
    Future<void> show(Key key) async {
      await tester.pumpWidget(AgoraScope(services: services,
        child: MaterialApp(home: AgoraChatsTab(key: key, chats: const Text('CHAT APP')))));
      await tester.pumpAndSettle();
      expect(find.text('CHAT APP'), findsOneWidget);
    }
    await show(const Key('a'));
    check(fake.chat.added).isEmpty();
    fake.on('POST /v1/chat/session', session);
    await show(const Key('b'));
    await show(const Key('c'));
    check(fake.chat.added.map((s) => s.apiKey)).deepEquals(['NEW']);
  });
}
