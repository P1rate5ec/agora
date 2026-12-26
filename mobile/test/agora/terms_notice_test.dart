import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/app.dart';

import 'fake_http.dart';
import 'screen_helpers.dart';

const _accept = 'POST /v1/account/terms/accept';

/// A member is asked once per version of the Terms and the Privacy policy, and nothing is blocked meanwhile.
void main() {
  late FakeBackend fake;

  void me({Map<String, Object?>? terms, String version = 'v2', bool before = true}) =>
    fake.on('GET /v1/account/me', {'user_id': 'u1', 'age_checked': true, 'terms': terms ?? {'version': version,
      'needs_acceptance': true, 'accepted_before': before, 'required': true}});

  setUp(() => fake = FakeBackend()
    ..on('GET /v1/profile/onboarding', {'needs_onboarding': false, 'completed': true})
    ..on('GET /v1/feed/home', {'items': <Object>[], 'feed_linked': true})
    ..on(_accept, {'accepted': true}));

  Future<void> open(WidgetTester tester, {String web = 'https://web.test'}) async {
    usePhone(tester);
    await tester.pumpWidget(const SizedBox());
    await tester.pumpWidget(AgoraApp(services: fake.services(), chats: const Text('CHATS'), webBase: web));
    await tester.pumpAndSettle();
  }

  testWidgets('a new version is asked about above the tabs; accepting sends the version and ends it', (tester) async {
    me();
    await open(tester);
    expect(find.textContaining('There is a new version'), findsOneWidget);
    await tester.tap(find.text('Alerts')); // nothing is blocked
    await tester.pumpAndSettle();
    await tester.tap(find.text('Chats'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('terms-accept')), findsNothing); // not above the chat app
    await tester.tap(find.text('Home'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('terms-accept')));
    await tester.pumpAndSettle();
    check(fake.lastBody(_accept)).deepEquals({'version': 'v2'});
    expect(find.byKey(const Key('terms-accept')), findsNothing);
  });

  testWidgets('"Not now" hides it until the next start', (tester) async {
    me(before: false);
    await open(tester);
    expect(find.text('Please read and accept the Terms and the Privacy policy.'), findsOneWidget);
    await tester.tap(find.byKey(const Key('terms-later')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('terms-accept')), findsNothing);
    check(count(fake, _accept)).equals(0);
    await open(tester);
    expect(find.byKey(const Key('terms-accept')), findsOneWidget);
  });

  testWidgets('a failure stays on screen; a version that changed meanwhile is the one accepted next', (tester) async {
    me();
    fake.on(_accept, http.Response('{"detail":"x"}', 500));
    await open(tester);
    await tester.tap(find.byKey(const Key('terms-accept')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Agora had a problem'), findsOneWidget);
    me(version: 'v3');
    fake.on(_accept, http.Response('{"detail":"The Terms changed.","code":"terms_changed"}', 409));
    await tester.tap(find.byKey(const Key('terms-accept')));
    await tester.pumpAndSettle();
    expect(find.text('The Terms changed.'), findsOneWidget);
    fake.on(_accept, {'accepted': true});
    await tester.tap(find.byKey(const Key('terms-accept')));
    await tester.pumpAndSettle();
    check(fake.lastBody(_accept)).deepEquals({'version': 'v3'});
  });

  testWidgets('not shown when accepted, by an older server, or in a build that cannot show the pages', (tester) async {
    me(terms: {'version': 'v2', 'needs_acceptance': false});
    await open(tester);
    expect(find.byKey(const Key('terms-accept')), findsNothing);
    me(terms: {});
    await open(tester);
    expect(find.byKey(const Key('terms-accept')), findsNothing);
    me();
    await open(tester, web: '');
    expect(find.byKey(const Key('terms-accept')), findsNothing);
  });

  testWidgets('comes before the profile reminder and fits at twice the text size', (tester) async {
    me();
    fake.on('GET /v1/profile/onboarding', {'needs_onboarding': false, 'deferred': true});
    tester.platformDispatcher.textScaleFactorTestValue = 2;
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    await open(tester);
    expect(find.byKey(const Key('profile-reminder')), findsNothing);
    await tester.ensureVisible(find.byKey(const Key('terms-later')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('terms-later')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('profile-reminder')), findsOneWidget);
  });
}
