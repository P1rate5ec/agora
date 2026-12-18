import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/chat/chats_tab.dart';
import 'package:zulip/agora/services.dart';

import 'fake_http.dart';

/// The Chats tab opens signed in with the Agora account: the chat engine's own "Choose account" /
/// log-in screens are never shown (the founder, 2026-12-18).
void main() {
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
}
