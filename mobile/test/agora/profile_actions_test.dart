import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/screens/profile.dart';
import 'package:zulip/agora/screens/requests.dart';

import 'fake_http.dart';
import 'screen_helpers.dart';

void main() {
  late FakeBackend fake;

  setUp(() => fake = FakeBackend()
    ..on('GET /v1/profile/u5', {'user_id': 'u5', 'display_name': 'Dana'})
    ..on('GET /v1/requests/connections', <Object>[])
    ..on('GET /v1/requests/outgoing', <Object>[])
    ..on('GET /v1/requests/incoming', <Object>[])
    ..on('GET /v1/feed/follow/u5', {'user_id': 'u5', 'following': false})
    ..on('GET /v1/moderation/mutes', <Object>[])
    ..on('GET /v1/moderation/restricts', [{'user_id': 'u5', 'display_name': 'Dana'}]));

  testWidgets('connect with a note; a refusal says why and can be tried again', (tester) async {
    fake.routes['POST /v1/requests'] = (_) => http.Response('{"detail": "daily connect request limit reached"}', 429);
    await tester.pumpWidget(screen(fake.services(), const ProfileScreen(userId: 'u5')));
    await tester.pumpAndSettle();
    Future<void> connect() async {
      await tapShown(tester, find.byKey(const Key('profile-connect')));
      await tester.enterText(find.byKey(const Key('connect-note')), 'Priors?');
      await tester.tap(find.byKey(const Key('connect-send')));
      await tester.pumpAndSettle();
    }
    await connect();
    expect(find.textContaining('Daily connect request limit reached.'), findsOneWidget);
    fake.on('POST /v1/requests', {'id': 'r1', 'status': 'pending'});
    await connect();
    check(fake.lastBody('POST /v1/requests')).deepEquals({'to_user_id': 'u5', 'note': 'Priors?'});
    expect(find.text('Request sent'), findsOneWidget);
  });

  testWidgets('connected: Message opens that private chat; the connection can be removed', (tester) async {
    fake
      ..on('GET /v1/requests/connections', [{'user_id': 'u5', 'display_name': 'Dana', 'conversation_id': 'dm:1,5'}])
      ..on('DELETE /v1/requests/connections/u5', {'ok': true});
    final s = fake.services();
    await tester.pumpWidget(screen(s, const ProfileScreen(userId: 'u5')));
    await tester.pumpAndSettle();
    await tapShown(tester, find.byKey(const Key('profile-message')));
    check(s.push.lastTap.value!.conversationId).equals('dm:1,5');
    await tapShown(tester, find.byKey(const Key('profile-disconnect')));
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    check(calls(fake)).contains('DELETE /v1/requests/connections/u5');
    expect(find.byKey(const Key('profile-connect')), findsOneWidget);
  });

  testWidgets('they asked first: answer it instead of sending another', (tester) async {
    fake.on('GET /v1/requests/incoming', [{'id': 'r1', 'from_user_id': 'u5', 'status': 'pending'}]);
    await tester.pumpWidget(screen(fake.services(), const ProfileScreen(userId: 'u5')));
    await tester.pumpAndSettle();
    await tapShown(tester, find.byKey(const Key('profile-answer')));
    expect(find.byType(RequestsPage), findsOneWidget);
  });

  testWidgets('mute, unrestrict, follow; a failure goes back', (tester) async {
    fake
      ..on('POST /v1/moderation/mutes/u5', {'user_id': 'u5'})
      ..on('DELETE /v1/moderation/restricts/u5', {'removed': true})
      ..routes['POST /v1/feed/follow/u5'] = (_) => http.Response('{}', 500);
    await tester.pumpWidget(screen(fake.services(), const ProfileScreen(userId: 'u5')));
    await tester.pumpAndSettle();
    expect(find.text('Unrestrict'), findsOneWidget); // the real state, not a guess
    await tapShown(tester, find.byKey(const Key('profile-mute')));
    check(calls(fake)).contains('POST /v1/moderation/mutes/u5');
    expect(find.text('Unmute'), findsOneWidget);
    await tapShown(tester, find.byKey(const Key('profile-restrict')));
    check(calls(fake)).contains('DELETE /v1/moderation/restricts/u5');
    expect(find.text('Restrict'), findsOneWidget);
    await tapShown(tester, find.byKey(const Key('profile-follow')));
    expect(find.text('Follow'), findsOneWidget);
  });

  testWidgets('states that cannot be read are not guessed; block and report stay', (tester) async {
    for (final k in ['GET /v1/requests/outgoing', 'GET /v1/feed/follow/u5', 'GET /v1/moderation/mutes']) {
      fake.routes[k] = (_) => http.Response('{}', 500);
    }
    await tester.pumpWidget(screen(fake.services(), const ProfileScreen(userId: 'u5')));
    await tester.pumpAndSettle();
    expect(find.text('Could not check if you are connected.'), findsOneWidget);
    expect(find.byKey(const Key('profile-follow')), findsNothing);
    expect(find.byKey(const Key('profile-mute')), findsNothing);
    expect(find.byKey(const Key('profile-block')), findsOneWidget);
    expect(find.byKey(const Key('profile-report')), findsOneWidget);
  });

  testWidgets('the connections list and the profile fit at twice the text size', (tester) async {
    fake.on('GET /v1/requests/connections',
      [{'user_id': 'u5', 'display_name': 'Dana', 'conversation_id': 'dm:1,5'}]);
    await checkLargeText(tester, fake.services(), const ProfileScreen(userId: 'u5'));
    await checkLargeText(tester, fake.services(), const RequestsPage(initialTab: 3));
    expect(find.byKey(const Key('message-u5')), findsOneWidget);
  });
}
