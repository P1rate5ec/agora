/// What happens to secure messages when the member signs out, deletes the account, or someone else signs in; and the
/// ways in to the screen.
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/api/agora_models.dart';
import 'package:zulip/agora/auth/device_wipe.dart';
import 'package:zulip/agora/features/features_hub.dart';
import 'package:zulip/agora/links.dart';
import 'package:zulip/agora/screens/settings.dart';
import 'package:zulip/agora/securemsg/ui/home.dart';
import 'package:zulip/agora/securemsg/vault.dart';

import 'fake_server.dart';
import 'ui_helpers.dart';

void main() {
  testWidgets('sign out: deleting is ticked; the keys, the file and the device on the account go', (tester) async {
    final w = SecureWorld(tester), p = w.phone('u_alice');
    await w.real(p.setUp);
    await w.open(p, child: const SettingsScreen(), size: const Size(400, 3000));
    await w.tap(k('sign-out'));
    await w.until(find.text(eraseSecureMessagesText));
    await w.tap(k('confirm-sign-out'));
    await w.wait(() => w.server.live('u_alice').isEmpty && p.keys.values.keys.every((x) => !x.startsWith('agora.securemsg')));
    expect(await w.real(() => p.session.isSetUp('u_alice')), isFalse);
  });

  testWidgets('sign out, unticked: they stay sealed for the same member', (tester) async {
    final w = SecureWorld(tester), p = w.phone('u_alice');
    await w.real(p.setUp);
    await w.open(p, child: const SettingsScreen(), size: const Size(400, 3000));
    await w.tap(k('sign-out'));
    await w.tap(k('erase-secure-messages'));
    expect(find.text(eraseSecureMessagesText), findsNothing);
    await w.tap(k('confirm-sign-out'));
    await w.wait(() => w.backend.chat.signOuts == 1);
    await w.wait(() => p.session.device == null);
    expect(p.keys.values.keys.toSet(), {deviceOwnerKey, Vault.keyName('u_alice')});
    expect(w.server.live('u_alice'), hasLength(1));
    final again = await w.real(() => p.session.open('u_alice'));
    expect(again!.userId, 'u_alice');
  });

  testWidgets('not set up here: the question does not mention them', (tester) async {
    final w = SecureWorld(tester), p = w.phone('u_alice');
    await w.open(p, child: const SettingsScreen(), size: const Size(400, 3000));
    await w.tap(k('sign-out'));
    await w.until(k('confirm-sign-out'));
    expect(k('erase-secure-messages'), findsNothing);
  });

  testWidgets('without a connection they are deleted here all the same', (tester) async {
    final w = SecureWorld(tester), p = w.phone('u_alice');
    await w.real(p.setUp);
    final s = await w.services(p);
    w.server.before = (_, _) => throw Exception('no network');
    await w.real(() => signOutAndWipe(s, eraseSecureMessages: true));
    expect(await w.real(() => p.session.isSetUp('u_alice')), isFalse);
    expect(p.keys.values.keys.where((x) => x.startsWith('agora.securemsg')), isEmpty);
  });

  testWidgets('deleting the account deletes them', (tester) async {
    final w = SecureWorld(tester), p = w.phone('u_alice');
    await w.real(p.setUp);
    w.backend.on('DELETE /v1/account/me', <String, Object?>{});
    await w.open(p, child: Scaffold(body: Builder(builder: (c) =>
      TextButton(onPressed: () => confirmDeleteAccount(c), child: const Text('go')))));
    await w.tap(find.text('go'));
    expect(says('Secure messages on this phone are deleted now'), findsOneWidget);
    await w.tap(k('confirm-delete'));
    await w.wait(() => p.keys.values.keys.every((x) => !x.startsWith('agora.securemsg')));
    expect(await w.real(() => p.session.isSetUp('u_alice')), isFalse);
  });

  testWidgets('another member signs in: everything of the one before goes', (tester) async {
    final w = SecureWorld(tester), p = w.phone('u_alice');
    final d = await w.real(p.setUp), s = await w.services(p);
    await w.real(() async {
      await signOutAndWipe(s);
      await claimDeviceFor(s, 'u_alice');
      expect(await p.session.isSetUp('u_alice'), isTrue);
      await signOutAndWipe(s);
      await claimDeviceFor(s, 'u_bob');
    });
    expect((d.isGone, p.dir.existsSync()), (true, false));
    expect(p.keys.values, {deviceOwnerKey: 'u_bob'});
  });

  testWidgets('in Tools when Agora has it on, with its label; not otherwise', (tester) async {
    final w = SecureWorld(tester), p = w.phone('u_alice');
    await w.open(p, child: const FeaturesHub());
    await w.until(find.text('Secure messages'));
    expect(find.text('Labs'), findsOneWidget);
    w.backend.on('GET /v1/features', {'modules': {'vault': 'labs'}});
    await w.open(p, child: const FeaturesHub());
    await w.until(find.text('Idea Vault'));
    expect(find.text('Secure messages'), findsNothing);
  });

  test('a notification opens the screen', () {
    for (final kind in ['new', 'new_device', 'device_approved', 'recovery', 'group_invite']) {
      final link = linkFor(AgoraNotification.fromJson({'id': 'n', 'kind': 'securemsg.$kind', 'title': 'x', 'body': '', 'created_at': '2026-12-20T10:00:00Z',
        'data': <String, Object?>{}}));
      expect(link!.screen!(), isA<SecureMessagesScreen>(), reason: kind);
    }
  });

  test('the archive closes with the last screen, not the first', () async {
    final server = FakeSecureServer(), p = FakePhone(server, 'u_alice');
    addTearDown(p.throwAway);
    final d = await p.setUp();
    p.session..enter()..enter()..leave();
    expect(d.isGone, isFalse);
    p.session.leave();
    expect(d.isGone, isTrue);
  });

}
