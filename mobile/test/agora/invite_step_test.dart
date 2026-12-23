import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/api/admission.dart';
import 'package:zulip/agora/api/json_http.dart';
import 'package:zulip/agora/screens/invite_step.dart';

import 'fake_http.dart';

const code = 'AGORA-ABCDE-FGHJK-MNPQR-STVWX';
final born = DateTime(1990, 3, 18);

Map<String, Object?> me({String state = 'invite_only', bool asks = true, String version = 'v1'}) => {
  'user_id': 'u1', 'age_checked': false,
  'admission': {'admitted': false, 'state': state},
  'terms': {'version': version, 'needs_acceptance': asks, 'required': asks, 'accepted_at': null},
};

http.Response refused(int status, String code, [String detail = 'Not now.']) =>
  http.Response('{"detail":"$detail","code":"$code"}', status);

Future<DoorController> show(WidgetTester tester, FakeBackend fake) async {
  final door = DoorController(AdmissionClient(fake.services().agora.http));
  addTearDown(door.dispose);
  await tester.pumpWidget(MaterialApp(home: Scaffold(body: SingleChildScrollView(
    child: DoorSection(controller: door, webBase: 'https://web.test')))));
  await door.load();
  await tester.pumpAndSettle();
  return door;
}

Future<void> enterCode(WidgetTester tester, [String text = code]) async {
  await tester.enterText(find.byKey(const Key('invite-code')), text);
  await tester.tap(find.byKey(const Key('use-invite')));
  await tester.pumpAndSettle();
}

void main() {
  test('codes are read like the server and the web read them', () {
    for (final t in [code, ' agora abcde fghjk mnpqr stvwx ', 'ABCDEFGHJKMNPQRSTVWX',
        'https://web.test/invite#code=$code', 'https://web.test/invite?code=$code&x=1']) {
      check(because: t, normaliseInviteCode(t)).equals(code);
    }
    check(normaliseInviteCode('AGORA-OIL00-00000-00000-00000')).equals('AGORA-01100-00000-00000-00000');
    for (final t in ['', 'AGORA-ABCDE', '${code}A', 'AGORA-UUUUU-FGHJK-MNPQR-STVWX']) {
      check(because: t, normaliseInviteCode(t)).isNull();
    }
  });

  test('a code beside a plain detail is readable, and the sentence stays the message', () async {
    final fake = FakeBackend()..on('POST /v1/account/confirm-age', refused(403, 'invite_required', 'You need an invite.'));
    try {
      await AdmissionClient(fake.services().agora.http).join(born);
      fail('expected a refusal');
    } on AgoraApiException catch (e) {
      check(e.message).equals('You need an invite.');
      check(doorRefusal(e)).equals(DoorRefusal.inviteRequired);
    }
  });

  test('an older server without admission or terms asks for nothing more', () {
    final s = DoorStatus.fromJson({'user_id': 'u1'});
    check(s.state).equals(DoorState.open);
    check(s.asksTerms).isFalse();
  });

  testWidgets('invite-only: code, then terms, then joining sends both', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/account/me', me())
      ..on('POST /v1/waitlist/invites/check', {'status': 'ready'})
      ..on('POST /v1/account/confirm-age', {'age_checked': true, 'adult_confirmed': true});
    final door = await show(tester, fake);
    expect(find.text('Agora is invite-only for now.'), findsOneWidget);
    check(door.asksBirthDate).isFalse();
    await enterCode(tester, 'https://web.test/invite#code=$code');
    check(fake.lastBody('POST /v1/waitlist/invites/check')).deepEquals({'code': code});
    expect(find.byKey(const Key('invite-ready')), findsOneWidget);
    check(door.asksBirthDate).isTrue();
    check(door.canContinue).isFalse();
    await tester.tap(find.byKey(const Key('accept-terms')));
    await tester.pumpAndSettle();
    check(door.canContinue).isTrue();
    check(await door.join(born)).isTrue();
    check(fake.lastBody('POST /v1/account/confirm-age'))
      .deepEquals({'birth_date': '1990-03-18', 'invite_code': code, 'terms_version': 'v1'});
  });

  testWidgets('empty, incomplete and used codes are explained in the field', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/account/me', me())
      ..on('POST /v1/waitlist/invites/check', {'status': 'invalid'});
    await show(tester, fake);
    await enterCode(tester, '');
    expect(find.text('Enter your invite code.'), findsOneWidget);
    await enterCode(tester, 'AGORA-ABC');
    expect(find.textContaining('does not look like a complete'), findsOneWidget);
    check(fake.requests.where((r) => r.method == 'POST')).isEmpty();
    await enterCode(tester);
    expect(find.textContaining('This invite does not work'), findsOneWidget);
  });

  testWidgets('open and no terms asked: nothing is shown and nothing extra is sent', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/account/me', me(state: 'open', asks: false))
      ..on('POST /v1/account/confirm-age', {'age_checked': true});
    final door = await show(tester, fake);
    expect(find.byType(Text), findsNothing);
    check(door.canContinue).isTrue();
    await door.join(born);
    check(fake.lastBody('POST /v1/account/confirm-age')).deepEquals({'birth_date': '1990-03-18'});
  });

  for (final (state, title) in [('paused', 'Agora is not taking new members right now.'), ('full', 'Agora is full right now.')]) {
    testWidgets('$state: said plainly, and trying again asks the server', (tester) async {
      final fake = FakeBackend()..on('GET /v1/account/me', me(state: state));
      final door = await show(tester, fake);
      expect(find.text(title), findsOneWidget);
      check(door.canContinue).isFalse();
      fake.on('GET /v1/account/me', me(state: 'open', asks: false));
      await tester.tap(find.byKey(const Key('door-retry')));
      await tester.pumpAndSettle();
      expect(find.text(title), findsNothing);
      check(door.canContinue).isTrue();
    });

    testWidgets('$state while joining replaces the form', (tester) async {
      final fake = FakeBackend()
        ..on('GET /v1/account/me', me(state: 'open', asks: false))
        ..on('POST /v1/account/confirm-age', refused(403, state));
      final door = await show(tester, fake);
      check(await door.join(born)).isFalse();
      await tester.pumpAndSettle();
      expect(find.text(title), findsOneWidget);
    });
  }

  testWidgets('an invite used by someone else meanwhile asks for another', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/account/me', me(asks: false))
      ..on('POST /v1/waitlist/invites/check', {'status': 'ready'})
      ..on('POST /v1/account/confirm-age', refused(403, 'invite_invalid'));
    final door = await show(tester, fake);
    await enterCode(tester);
    check(await door.join(born)).isFalse();
    await tester.pumpAndSettle();
    expect(find.textContaining('This invite does not work'), findsOneWidget);
    check(door.hasInvite).isFalse();
  });

  testWidgets('Agora became invite-only after the step was opened', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/account/me', me(state: 'open', asks: false))
      ..on('POST /v1/account/confirm-age', refused(403, 'invite_required'));
    final door = await show(tester, fake);
    fake.on('GET /v1/account/me', me(asks: false));
    check(await door.join(born)).isFalse();
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('invite-code')), findsOneWidget);
  });

  testWidgets('newer terms: says so, clears the tick and sends the new version', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/account/me', me(state: 'open'))
      ..on('POST /v1/account/confirm-age', refused(409, 'terms_changed', 'The Terms changed. Please read them again.'));
    final door = await show(tester, fake);
    door.setAgreed(true);
    fake.on('GET /v1/account/me', me(state: 'open', version: 'v2'));
    check(await door.join(born)).isFalse();
    await tester.pumpAndSettle();
    expect(find.text('The Terms changed. Please read them again.'), findsOneWidget);
    check(door.agreed).isFalse();
    door.setAgreed(true);
    fake.on('POST /v1/account/confirm-age', {'age_checked': true});
    check(await door.join(born)).isTrue();
    check(fake.lastBody('POST /v1/account/confirm-age')['terms_version']).equals('v2');
  });

  testWidgets('a refused age check is not a door refusal: it is thrown for the age step to show', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/account/me', me(state: 'open', asks: false))
      ..on('POST /v1/account/confirm-age', http.Response('{"detail":"We can\'t create an account."}', 403));
    final door = await show(tester, fake);
    await check(door.join(born)).throws<AgoraApiException>();
  });

  testWidgets('no connection: an error with a way to try again', (tester) async {
    final fake = FakeBackend()..on('GET /v1/account/me', http.Response('', 503));
    await show(tester, fake);
    expect(find.text('Try again'), findsOneWidget);
    fake.on('GET /v1/account/me', me());
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('invite-code')), findsOneWidget);
  });

  testWidgets('small phone with large text: nothing overflows', (tester) async {
    tester.view.physicalSize = const Size(320, 640);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    tester.platformDispatcher.textScaleFactorTestValue = 2;
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    final fake = FakeBackend()
      ..on('GET /v1/account/me', me())
      ..on('POST /v1/waitlist/invites/check', {'status': 'ready'});
    await show(tester, fake);
    await tester.enterText(find.byKey(const Key('invite-code')), code);
    await tester.ensureVisible(find.byKey(const Key('use-invite')));
    await tester.tap(find.byKey(const Key('use-invite')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('accept-terms')), findsOneWidget);
    check(tester.takeException()).isNull();
  });
}
