import 'dart:io';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/auth/device_wipe.dart';
import 'package:zulip/agora/auth/oidc_browser.dart';
import 'package:zulip/agora/auth/reauth.dart';
import 'package:zulip/agora/auth/token_store.dart';
import 'package:zulip/agora/screens/security.dart';
import 'package:zulip/agora/services.dart';

import 'fake_http.dart';
import 'screen_helpers.dart';

Map<String, Object?> overview({bool app = false, bool codes = false, int? left}) => {
  'password': true, 'password_set_at': '2026-12-01T10:00:00Z', 'authenticator_app': app, 'passkeys': 0,
  'recovery_codes': codes, 'recovery_codes_left': left, 'two_factor': app,
  'checkup': [
    {'key': 'password', 'title': 'Use a password', 'done': true},
    {'key': 'two_factor', 'title': 'Turn on two-step sign-in', 'done': app}]};

void main() {
  late FakeBackend fake;
  late BrowserTokens tokens;
  late AgoraServices s;

  setUp(() {
    fake = FakeBackend()
      ..on('GET /v1/security/overview', overview())
      ..on('GET /v1/account/me', {'user_id': 'u1', 'status': 'active'})
      ..on('GET /v1/security/known-devices', {'items': [
        {'device': 'Firefox on Linux', 'first_seen': '2026-10-01T10:00:00Z', 'last_seen': '2026-12-20T10:00:00Z'}]})
      ..on('GET /v1/security/setup/totp', {'method': 'totp', 'action': 'CONFIGURE_TOTP', 'url': 'http://id.test/x'})
      ..on('GET /v1/security/setup/recovery-codes', {'method': 'recovery-codes',
        'action': 'CONFIGURE_RECOVERY_AUTHN_CODES', 'url': 'http://id.test/x'});
    tokens = BrowserTokens();
    s = fake.services(tokenProvider: tokens, store: MemoryTokenStore()..values[deviceOwnerKey] = 'u1');
  });

  testWidgets('two-step sign-in is set up on the sign-in page, never in the app', (tester) async {
    usePhone(tester);
    await tester.pumpWidget(screen(s, const SecurityScreen()));
    await tester.pumpAndSettle();
    expect(find.text('Off'), findsOneWidget);
    // Recovery codes wait for the authenticator app.
    check(tester.widget<OutlinedButton>(find.byKey(const Key('setup-recovery-codes'))).onPressed).isNull();
    fake.on('GET /v1/security/overview', overview(app: true));
    await tapShown(tester, find.byKey(const Key('setup-totp')));
    check(tokens.steps).deepEquals(['CONFIGURE_TOTP']);
    expect(find.byType(TextField), findsNothing);
    expect(find.text('Done. Your sign-in settings are updated.'), findsOneWidget);
    expect(find.textContaining("you'll enter a code from the app"), findsOneWidget);
    await tapShown(tester, find.byKey(const Key('setup-recovery-codes')));
    check(tokens.steps).deepEquals(['CONFIGURE_TOTP', 'CONFIGURE_RECOVERY_AUTHN_CODES']);
  });

  testWidgets('few recovery codes left: says to make a new set', (tester) async {
    fake.on('GET /v1/security/overview', overview(app: true, codes: true, left: 2));
    await tester.pumpWidget(screen(s, const SecurityScreen()));
    await tester.pumpAndSettle();
    expect(find.text('Only 2 left: make a new set'), findsOneWidget);
    expect(find.bySemanticsLabel('Make a new set of recovery codes'), findsOneWidget);
  });

  testWidgets('closing the browser or backing out changes nothing and is not an error', (tester) async {
    tokens.failure = const SignInCancelled();
    await tester.pumpWidget(screen(s, const SecurityScreen()));
    await tester.pumpAndSettle();
    await tapShown(tester, find.byKey(const Key('setup-totp')));
    expect(find.text('Nothing was changed.'), findsOneWidget);
    tokens
      ..failure = null
      ..finished = false;
    await tapShown(tester, find.byKey(const Key('setup-totp')));
    expect(find.text('Nothing was changed.'), findsOneWidget);
  });

  testWidgets('someone else signs in on the sign-in page: they are signed out, the screen closes', (tester) async {
    fake.on('GET /v1/account/me', {'user_id': 'u2', 'status': 'active'});
    await tester.pumpWidget(screen(s, Builder(builder: (context) => Scaffold(body: TextButton(
      onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const SecurityScreen())),
      child: const Text('open'))))));
    await tester.tap(find.text('open'));
    await tester.pumpAndSettle();
    await tapShown(tester, find.byKey(const Key('setup-totp')));
    expect(find.byType(SecurityScreen), findsNothing);
    expect(find.text(otherMemberText), findsOneWidget);
    check(await tokens.accessToken()).isNull();
  });

  testWidgets('sign-in settings unavailable, or an unknown step: no browser opens', (tester) async {
    fake.routes['GET /v1/security/setup/totp'] = (_) => http.Response('{"detail":"unavailable"}', 503);
    await tester.pumpWidget(screen(s, const SecurityScreen()));
    await tester.pumpAndSettle();
    await tapShown(tester, find.byKey(const Key('setup-totp')));
    expect(find.textContaining("Couldn't open sign-in settings."), findsOneWidget);
    fake.on('GET /v1/security/setup/totp', {'action': 'delete_account'});
    await tapShown(tester, find.byKey(const Key('setup-totp')));
    expect(find.textContaining("Couldn't open sign-in settings."), findsOneWidget);
    check(tokens.steps).isEmpty();
  });

  testWidgets('a build without browser sign-in says so', (tester) async {
    await tester.pumpWidget(screen(fake.services(), const SecurityScreen()));
    await tester.pumpAndSettle();
    await tapShown(tester, find.byKey(const Key('setup-totp')));
    expect(find.text('Sign-in settings cannot be changed from this version of the app.'), findsOneWidget);
  });

  testWidgets('offline: retry; recent sign-ins fail on their own', (tester) async {
    fake.routes['GET /v1/security/overview'] = (_) => throw const SocketException('offline');
    await tester.pumpWidget(screen(s, const SecurityScreen()));
    await tester.pumpAndSettle();
    expect(find.textContaining("Can't reach Agora"), findsOneWidget);
    fake
      ..on('GET /v1/security/overview', overview())
      ..routes['GET /v1/security/known-devices'] = (_) => http.Response('{}', 500);
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.text('Authenticator app'), findsOneWidget);
    await tester.scrollUntilVisible(find.text('Could not load your recent sign-ins.'), 200,
      scrollable: find.byType(Scrollable).first);
  });

  testWidgets('fits at twice the text size', (tester) async {
    await checkLargeText(tester, s, const SecurityScreen());
  });
}
