import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/app.dart';
import 'package:zulip/agora/auth/device_wipe.dart';
import 'package:zulip/agora/auth/token_store.dart';
import 'package:zulip/agora/push/push.dart';
import 'package:zulip/agora/screens/requests.dart' show InterviewMemory;
import 'package:zulip/agora/screens/settings.dart';
import 'package:zulip/agora/services.dart';
import 'package:zulip/agora/vault/vault_keys.dart';

import 'fake_http.dart';

/// Audit N6 (third pass): signing out must leave nothing of the member on the phone.
class _Source extends PushTokenSource {
  _Source(this.value);

  String? value;
  int deletes = 0;

  @override
  String get platform => 'android';

  @override
  Future<String?> token() async => value;

  @override
  Future<void> deleteToken() async {
    deletes++;
    value = null;
  }
}

/// What member 1 leaves on the phone before this fix: vault seed, remembered calls,
/// a feed token, the owner marker, a chat account.
MemoryTokenStore _member1Store() => MemoryTokenStore()
  ..values[VaultKeys.key] = 'c2VlZC1vZi1tZW1iZXIx'
  ..values[InterviewMemory.key] = '[{"id":"iv1","jitsi_url":"https://meet.test/a"}]'
  ..values['agora.mastodon.token'] = 'masto-u1'
  ..values[deviceOwnerKey] = 'u1';

Widget _settings(AgoraServices s) =>
  AgoraScope(services: s, child: const MaterialApp(home: SettingsScreen()));

void main() {
  late FakeBackend fake;
  late MemoryTokenStore store;
  late _Source source;
  late AgoraServices s;

  setUp(() {
    fake = FakeBackend()
      ..on('DELETE /v1/notifications/devices', {'deleted': 1})
      ..on('POST /v1/security/sign-out-everywhere', {'ended': 3});
    fake.chat.accounts.add('zulip-u1');
    store = _member1Store();
    source = _Source('fcm-1');
    final base = fake.services();
    s = fake.services(store: store, push: PushService(agora: base.agora, source: source));
  });

  void checkWiped() {
    check(store.values).isEmpty();
    check(fake.chat.signOuts).equals(1);
    check(fake.chat.accounts).isEmpty();
    // The device registration from an earlier app run (not this session) is removed too.
    check(fake.last('DELETE /v1/notifications/devices').url.queryParameters['token']).equals('fcm-1');
    check(source.deletes).equals(1);
  }

  testWidgets('sign out wipes chat, push, vault seed, calls and tokens', (tester) async {
    await tester.pumpWidget(_settings(s));
    await tester.tap(find.byKey(const Key('sign-out')));
    await tester.pumpAndSettle();
    checkWiped();
    check(await s.tokens.accessToken()).isNull();
    check(fake.requests.where((r) => r.url.path == '/v1/security/sign-out-everywhere')).isEmpty();
  });

  testWidgets('sign out everywhere ends server sessions first, then wipes', (tester) async {
    await tester.pumpWidget(_settings(s));
    await tester.ensureVisible(find.byKey(const Key('sign-out-everywhere')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('sign-out-everywhere')));
    await tester.pumpAndSettle();
    final paths = fake.requests.map((r) => '${r.method} ${r.url.path}').toList();
    check(paths.indexOf('POST /v1/security/sign-out-everywhere'))
      .isLessThan(paths.indexOf('DELETE /v1/notifications/devices'));
    checkWiped();
    check(await s.tokens.accessToken()).isNull();
  });

  testWidgets('sign out everywhere failing changes nothing, so the member can retry', (tester) async {
    fake.on('POST /v1/security/sign-out-everywhere', http.Response('{"detail":"down"}', 503));
    await tester.pumpWidget(_settings(s));
    await tester.ensureVisible(find.byKey(const Key('sign-out-everywhere')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('sign-out-everywhere')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Could not sign out everywhere'), findsOneWidget);
    check(store.values.keys).contains(VaultKeys.key);
    check(fake.chat.signOuts).equals(0);
    check(await s.tokens.accessToken()).equals('dev:alice');
  });

  test('one failing step does not stop the rest of the wipe', () async {
    fake.on('DELETE /v1/notifications/devices', http.Response('{"detail":"boom"}', 500));
    final failingChat = _FailingChat();
    final base = fake.services(store: store, push: PushService(agora: s.agora, source: source));
    final services = AgoraServices(agora: base.agora, mastodon: base.mastodon, tokens: base.tokens,
      store: store, push: base.push, chat: failingChat);
    await signOutAndWipe(services);
    check(store.values).isEmpty();
    check(source.deletes).equals(1);
    check(await services.tokens.accessToken()).isNull();
  });

  group('a different member signs in on the same phone', () {
    test('wipes the previous member, keeps the new sign-in', () async {
      store.values['agora.oidc.tokens'] = '{"access_token":"u2"}';
      await claimDeviceFor(s, 'u2', keep: {'agora.oidc.tokens'});
      check(store.values).deepEquals({'agora.oidc.tokens': '{"access_token":"u2"}', deviceOwnerKey: 'u2'});
      check(fake.chat.signOuts).equals(1);
    });

    test('same member: nothing is touched', () async {
      await claimDeviceFor(s, 'u1');
      check(store.values.keys).contains(VaultKeys.key);
      check(fake.chat.signOuts).equals(0);
    });

    test('data of unknown owner (older app version) is wiped', () async {
      store.values.remove(deviceOwnerKey);
      await claimDeviceFor(s, 'u2');
      check(store.values).deepEquals({deviceOwnerKey: 'u2'});
      check(fake.chat.signOuts).equals(1);
    });

    test('fresh phone: only the owner is recorded', () async {
      store.values.clear();
      await claimDeviceFor(s, 'u2');
      check(store.values).deepEquals({deviceOwnerKey: 'u2'});
      check(fake.chat.signOuts).equals(0);
    });

    testWidgets('the gate wipes before showing anything', (tester) async {
      fake
        ..on('GET /v1/account/me', {'user_id': 'u2', 'age_checked': true})
        ..on('GET /v1/profile/onboarding', {'completed': true})
        ..on('GET /v1/feed/home', {'items': <Object>[], 'feed_linked': true});
      await tester.pumpWidget(AgoraApp(services: s, chats: const Text('CHATS')));
      await tester.pumpAndSettle();
      check(store.values).deepEquals({deviceOwnerKey: 'u2'});
      check(fake.chat.accounts).isEmpty();
    });
  });
}

class _FailingChat implements ChatSessions {
  @override
  Future<void> signOutAll() async => throw StateError('chat store unavailable');
}
