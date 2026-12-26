import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/app.dart';
import 'package:zulip/agora/screens/onboarding.dart';
import 'package:zulip/agora/services.dart';

import 'fake_http.dart';
import 'screen_helpers.dart';

Widget host(AgoraServices s, Widget child) =>
  AgoraScope(services: s, child: MaterialApp(home: child));

void main() {
  testWidgets('onboarding asks for a date of birth once, then saves steps', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/account/me', {'user_id': 'u1', 'age_checked': false})
      ..on('POST /v1/account/confirm-age', {'age_checked': true, 'adult_confirmed': true})
      ..on('GET /v1/profile/me', {'user_id': 'u1', 'display_name': 'A'})
      ..on('PUT /v1/profile/onboarding', {'steps': <Object>[], 'completed': false})
      ..on('POST /v1/profile/onboarding/finish', {'steps': <Object>[], 'completed': true});
    var done = false;
    await tester.pumpWidget(host(fake.services(), OnboardingFlow(onDone: () => done = true)));
    await tester.pumpAndSettle();
    final next = find.byKey(const Key('onboarding-next'));
    check(tester.widget<FilledButton>(next).onPressed).isNull();
    expect(find.text('Agora is for adults 18 and over.'), findsOneWidget);
    await tester.tap(find.byKey(const Key('birth-date')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('OK'));  // the picker opens on a valid default date
    await tester.pumpAndSettle();
    await tester.tap(next);
    await tester.pumpAndSettle();
    check(fake.lastBody('POST /v1/account/confirm-age').keys.toList()).deepEquals(['birth_date']);
    expect(find.text('About you'), findsOneWidget);

    await tester.enterText(find.widgetWithText(TextField, 'Display name'), 'Alice');
    await tester.tap(next);
    await tester.pumpAndSettle();
    check(fake.lastBody('PUT /v1/profile/onboarding'))
      .deepEquals({'step': 'basics', 'data': {'display_name': 'Alice'}, 'skip': false});

    for (var i = 0; i < 2; i++) {
      await tester.tap(find.text('Skip for now'));
      await tester.pumpAndSettle();
    }
    check(fake.lastBody('PUT /v1/profile/onboarding'))
      .deepEquals({'step': 'goals', 'data': <String, Object?>{}, 'skip': true});
    await tapShown(tester, find.text('Finish'));
    check(done).isTrue();
  });

  testWidgets('gate shows shell when onboarding is complete', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/account/me', {'user_id': 'u1', 'adult_confirmed': true})
      ..on('GET /v1/profile/onboarding', {'steps': <Object>[], 'completed': true})
      ..on('GET /v1/feed/home', {'items': <Object>[], 'feed_linked': true});
    await tester.pumpWidget(AgoraApp(services: fake.services(), chats: const Text('CHATS')));
    await tester.pumpAndSettle();
    expect(find.text('Discover'), findsOneWidget);
    expect(find.text('Date of birth'), findsNothing);
  });

  // Age gate: adults only for now (the founder 2026-12-12; the server enforces it with AGORA_MIN_AGE).
  // A one-time date-of-birth check; only the outcome is kept.
  testWidgets('gate shows the 18+ date-of-birth step for accounts without an age check', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/account/me', {'user_id': 'u1', 'age_checked': false, 'adult_confirmed': false});
    await tester.pumpWidget(AgoraApp(services: fake.services(), chats: const Text('CHATS')));
    await tester.pumpAndSettle();
    expect(find.text('Confirm your age'), findsOneWidget);
    expect(find.text('Date of birth'), findsOneWidget);
    expect(find.text('Agora is for adults 18 and over.'), findsOneWidget);
    // Nothing else is asked of the server before the check: every other route is refused until then.
    check(fake.requests.map((r) => r.url.path)).deepEquals(['/v1/account/me', '/v1/account/me']);
    expect(find.text('CHATS'), findsNothing);
  });

  testWidgets('after the age check the gate asks the server again and shows the profile steps', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/account/me', {'user_id': 'u1', 'age_checked': false, 'adult_confirmed': false})
      ..on('POST /v1/account/confirm-age', {'age_checked': true, 'adult_confirmed': true})
      ..on('GET /v1/profile/me', {'user_id': 'u1'})
      ..on('GET /v1/profile/onboarding', {'steps': <Object>[], 'completed': false});
    await tester.pumpWidget(AgoraApp(services: fake.services(), chats: const Text('CHATS')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('birth-date')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('OK'));
    await tester.pumpAndSettle();
    fake.on('GET /v1/account/me', {'user_id': 'u1', 'age_checked': true, 'adult_confirmed': true});
    await tester.tap(find.byKey(const Key('onboarding-next')));
    await tester.pumpAndSettle();
    expect(find.text('About you'), findsOneWidget);
    expect(find.text('Date of birth'), findsNothing);
  });

  testWidgets('a refused age check says so in plain words, on the age step', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/account/me', {'user_id': 'u1', 'age_checked': false})
      ..on('POST /v1/account/confirm-age', http.Response(
        '{"detail":"We can\'t create an Agora account for you right now."}', 403));
    await tester.pumpWidget(AgoraApp(services: fake.services(), chats: const Text('CHATS')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('birth-date')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('OK'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('onboarding-next')));
    await tester.pumpAndSettle();
    expect(find.text("We can't create an Agora account for you right now."), findsOneWidget);
    expect(find.textContaining('AgoraApiException'), findsNothing);
    expect(find.text('Confirm your age'), findsOneWidget);
  });

  testWidgets('an older server that refuses onboarding before the age check still gets the age step', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/account/me', {'user_id': 'u1', 'age_checked': true})
      ..on('GET /v1/profile/onboarding', http.Response(
        '{"detail":"finish the age check first (POST /v1/account/confirm-age)"}', 403));
    await tester.pumpWidget(AgoraApp(services: fake.services(), chats: const Text('CHATS')));
    await tester.pumpAndSettle();
    expect(find.text('Confirm your age'), findsOneWidget);
    expect(find.textContaining('/v1/'), findsNothing);
  });

  testWidgets('an unreachable server shows a plain message and no way into the tabs', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/account/me', http.Response('{"detail":"boom"}', 502));
    await tester.pumpWidget(AgoraApp(services: fake.services(), chats: const Text('CHATS')));
    await tester.pumpAndSettle();
    expect(find.text("Couldn't open Agora"), findsOneWidget);
    expect(find.text('Agora had a problem on its side. Try again in a moment.'), findsOneWidget);
    expect(find.text('Continue to chats'), findsNothing);
    expect(find.textContaining('AgoraApiException'), findsNothing);
  });

  testWidgets('a screen refused for the age check sends the member back to the age step', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/account/me', {'user_id': 'u1', 'age_checked': true})
      ..on('GET /v1/profile/onboarding', {'steps': <Object>[], 'completed': true})
      ..on('GET /v1/feed/home', http.Response(
        '{"detail":"finish the age check first (POST /v1/account/confirm-age)"}', 403));
    await tester.pumpWidget(AgoraApp(services: fake.services(), chats: const Text('CHATS')));
    await tester.pumpAndSettle();
    expect(find.text('Confirm your age'), findsOneWidget);
    expect(find.textContaining('finish the age check'), findsNothing);
  });

  testWidgets('gate lets a checked 13-17 member (not adult) into the shell', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/account/me', {'user_id': 'u1', 'age_checked': true, 'adult_confirmed': false})
      ..on('GET /v1/profile/onboarding', {'steps': <Object>[], 'completed': true})
      ..on('GET /v1/feed/home', {'items': <Object>[], 'feed_linked': true});
    await tester.pumpWidget(AgoraApp(services: fake.services(), chats: const Text('CHATS')));
    await tester.pumpAndSettle();
    expect(find.text('Discover'), findsOneWidget);
    expect(find.text('Date of birth'), findsNothing);
  });

  testWidgets('age-checked member with unfinished profile skips the date step', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/account/me', {'user_id': 'u1', 'age_checked': true, 'adult_confirmed': false})
      ..on('GET /v1/profile/me', {'user_id': 'u1'})
      ..on('GET /v1/profile/onboarding', {'steps': <Object>[], 'completed': false});
    await tester.pumpWidget(AgoraApp(services: fake.services(), chats: const Text('CHATS')));
    await tester.pumpAndSettle();
    expect(find.text('About you'), findsOneWidget);
    expect(find.text('Date of birth'), findsNothing);
  });
}
