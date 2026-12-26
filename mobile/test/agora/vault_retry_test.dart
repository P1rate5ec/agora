/// Agora did what it was asked and the answer got lost: nothing is lost, done twice, or called wrong. And what is secret
/// does not stay behind on the phone or in the list of recent apps.
library;

import 'dart:convert';
import 'dart:typed_data';

import 'package:checks/checks.dart';
// ignore: depend_on_referenced_packages -- comes with file_picker; only this test stands in for it
import 'package:file_picker_platform_interface/file_picker_platform_interface.dart';
import 'package:flutter/services.dart' show PlatformException;
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/auth/device_wipe.dart';
import 'package:zulip/agora/features/vault_screen.dart';
import 'package:zulip/agora/vault/screens/helping_others.dart';
import 'package:zulip/agora/vault/screens/recovery.dart';
import 'package:zulip/agora/vault/screens/recovery_key.dart';
import 'package:zulip/agora/vault/vault_api.dart';
import 'package:zulip/agora/vault/vault_crypto.dart';
import 'package:zulip/agora/vault/vault_files.dart';
import 'package:zulip/agora/vault/vault_recovery.dart';

import 'vault_fake.dart';

const _backup = 'PUT /v1/vault/keys/me/backup';
final _keyText = RegExp(r'^([0-9A-Z]{4}-){13}[0-9A-Z]{4}$');

Finder button(String text) => find.ancestor(of: find.text(text), matching: find.byWidgetPredicate((w) => w is ButtonStyleButton));

/// The server does it, and the phone never hears.
void lose(VaultServer v, String call) {
  final real = v.fake.routes[call]!;
  v.fake.routes[call] = (r) {
    real(r);
    v.fake.routes[call] = real;
    throw http.ClientException('connection reset');
  };
}

void offline(VaultServer v, String call) => v.fake.routes[call] = (_) => throw http.ClientException('no network');

/// The phone's own file screens, which leave a copy of what they handled.
class _Picker extends FilePickerPlatform {
  final Map<String, List<int>> left = {};
  bool fails = false;

  @override
  Future<Uri?> saveFile({required String fileName, required Uint8List bytes, required String mimeType, String? dialogTitle,
      String? initialDirectory, void Function(FilePickerStatus)? onFileSaving,
      WindowsOptions windowsOptions = const WindowsOptions(), LinuxOptions linuxOptions = const LinuxOptions(),
      WebOptions webOptions = const WebOptions()}) async {
    left[fileName] = bytes;
    if (fails) throw PlatformException(code: 'full');
    return Uri.file('/x');
  }

  @override
  Future<bool?> clearTemporaryFiles() async {
    left.clear();
    return true;
  }
}

void main() {
  late VaultServer v;
  setUp(() => v = VaultServer());

  Future<T> real<T>(WidgetTester tester, Future<T> Function() run) async => (await tester.runAsync(run)) as T;

  Future<String> makeKey(WidgetTester tester) async {
    await real(tester, () => v.withKey(1));
    v.backup = {'version': 1, 'ciphertext': 'AAAA', 'nonce': 'AAAA', 'key_check': 'OLD', 'created_at': when, 'updated_at': when,
      'can_change': true, 'previous': <Object>[]};
    await show(tester, v, VaultRecoveryScreen(keys: v.keys));
    await tap(tester, button('Replace'));
    await tap(tester, button('Make my recovery key'));
    return tester.widgetList<Text>(find.byType(Text)).map((w) => w.data ?? '').firstWhere(_keyText.hasMatch);
  }

  Future<void> turnOn(WidgetTester tester, String text) async {
    final label = tester.widgetList<TextField>(find.byType(TextField)).map((f) => f.decoration!.labelText!)
      .firstWhere((l) => l.startsWith('Type group'));
    final n = int.parse(RegExp(r'\d+').firstMatch(label)!.group(0)!);
    await tester.enterText(find.widgetWithText(TextField, label), text.split('-')[n - 1]);
    await tap(tester, button('I saved it, turn on recovery'));
  }

  group('a new recovery key', () {
    testWidgets('that was saved is called saved', (tester) async {
      final text = await makeKey(tester);
      lose(v, _backup);
      await turnOn(tester, text);
      expect(find.textContaining('Recovery key saved.'), findsOneWidget);
      check(v.backup!['key_check']).not((it) => it.equals('OLD'));
    });

    testWidgets('stays on screen while nobody knows, and the very same one is sent again', (tester) async {
      final text = await makeKey(tester);
      lose(v, _backup);
      final get = v.fake.routes['GET /v1/vault/keys/me/backup']!;
      offline(v, 'GET /v1/vault/keys/me/backup');
      await turnOn(tester, text);
      expect(find.textContaining('it may already be active'), findsOneWidget);
      final first = v.fake.last(_backup).body;
      await tap(tester, find.byType(BackButton));
      expect(find.text('Leave without knowing?'), findsOneWidget);
      await tap(tester, find.text('Stay'));
      expect(find.text(text), findsOneWidget);
      v.fake.routes['GET /v1/vault/keys/me/backup'] = get;
      await turnOn(tester, text);
      expect(find.textContaining('Recovery key saved.'), findsOneWidget);
      check(v.fake.last(_backup).body).equals(first);
      check(v.backup!['previous'] as List).isA<List<Object?>>().has((l) => l.length, 'length').equals(1);
    });

    testWidgets('going back after a lost answer looks first', (tester) async {
      final text = await makeKey(tester);
      lose(v, _backup);
      final get = v.fake.routes['GET /v1/vault/keys/me/backup']!;
      offline(v, 'GET /v1/vault/keys/me/backup');
      await turnOn(tester, text);
      v.fake.routes['GET /v1/vault/keys/me/backup'] = get;
      await tap(tester, find.byType(BackButton));
      expect(find.textContaining('It was saved after all, and it is active.'), findsOneWidget);
    });
  });

  testWidgets('a request for help can be finished here though its answer got lost', (tester) async {
    await real(tester, () => v.withKey(1));
    final long = await real(tester, () => VaultIdentity.fromSeed(List.filled(32, 5)));
    await real(tester, () => v.keys.saveRecoveryKey(long)); // of a request long ago
    await show(tester, v, VaultRecoveryScreen(keys: v.keys));
    await tap(tester, find.text('Restore with help from my trusted contacts'));
    lose(v, 'POST /v1/vault/recovery/requests');
    await tap(tester, button('Ask my trusted contacts'));
    await tap(tester, find.byKey(const Key('confirm-run')));
    final temp = v.request!['temp_public_key'] as String;
    expect(find.text(await real(tester, () => safetyCode(temp))), findsOneWidget);
    expect(find.textContaining('not started on this phone'), findsNothing);
    check(await real(tester, () => v.keys.recoveryKey(temp))).isNotNull();
    check(await real(tester, () => v.keys.recoveryKey(long.publicKeyB64))).isNull(); // that one is over
  });

  test('the key for the next request stands beside the open one, and survives other changes', () async {
    final open = await v.withKey(4);
    await v.keys.saveRecoveryKey(open);
    final next = await v.keys.nextRecoveryKey();
    check((await v.keys.nextRecoveryKey()).publicKeyB64).equals(next.publicKeyB64);
    await v.keys.adopt(await VaultIdentity.fromSeed(List.filled(32, 6)));
    await v.keys.keepEarlier(await VaultIdentity.fromSeed(List.filled(32, 7)));
    check(await v.keys.recoveryKey('someone else')).isNull();
    check(await v.keys.recoveryKey(open.publicKeyB64)).isNotNull();
    check(await v.keys.recoveryKey(next.publicKeyB64)).isNotNull();
    check(await v.keys.recoveryKey(open.publicKeyB64)).isNull();
    await v.keys.saveRecoveryKey(null);
    check(await v.keys.recoveryKey(next.publicKeyB64)).isNull();
  });

  testWidgets('an approval sent again is the same piece', (tester) async {
    final me = await real(tester, () => v.withKey(1));
    final temp = await real(tester, () => VaultIdentity.fromSeed(List.filled(32, 8)));
    await real(tester, () => v.askMe(me, temp));
    const call = 'POST /v1/vault/recovery/requests/in9/approve';
    await show(tester, v, ApproveRecoveryScreen(keys: v.keys, request: IncomingRequest.fromJson((v.incoming.first as Map).cast())));
    await tap(tester, find.byType(CheckboxListTile));
    await tester.enterText(find.byType(TextField), await real(tester, () => safetyCode(temp.publicKeyB64)));
    lose(v, call);
    await tap(tester, button('Approve'));
    final first = v.fake.last(call).body;
    await tap(tester, button('Approve'));
    check(v.fake.last(call).body).equals(first);
    check(v.fake.requests.where((r) => r.url.path.endsWith('/approve')).length).equals(2);
  });

  testWidgets('a share whose answer got lost shows in the list, and is sent again unchanged', (tester) async {
    final me = await real(tester, () => v.withKey(1));
    await real(tester, () => v.addEntry(me, 'graphene ink', title: 'Plan B'));
    v.contactKey('u2', await real(tester, () => VaultIdentity.fromSeed(List.filled(32, 2))));
    await show(tester, v, const VaultScreen());
    await tap(tester, find.text('Plan B'));
    await tap(tester, find.text('Share'));
    await tap(tester, find.byKey(const Key('share-with')));
    await tap(tester, find.text('Bob Reyes').last);
    const call = 'POST /v1/vault/entries/v1/shares';
    lose(v, call);
    await tap(tester, button('Share with Bob Reyes'));
    expect(find.textContaining('Bob Reyes may have it already'), findsOneWidget);
    expect(find.textContaining('Can open it'), findsOneWidget);
    final first = v.fake.last(call).body;
    await tap(tester, button('Share with Bob Reyes'));
    check(v.fake.last(call).body).equals(first);
    expect(find.textContaining('Bob Reyes can open it until'), findsOneWidget);
  });

  testWidgets('deleting again what is already deleted is no error', (tester) async {
    final me = await real(tester, () => v.withKey(1));
    await real(tester, () => v.addEntry(me, 'graphene ink', title: 'Plan B'));
    await show(tester, v, const VaultScreen());
    await tap(tester, find.text('Plan B'));
    v.entries.clear();
    v.fake.routes['DELETE /v1/vault/entries/v1'] = (_) => answer(404, {'detail': 'entry not found'});
    await tap(tester, find.text('Delete'));
    await tap(tester, find.byKey(const Key('confirm-run')));
    expect(find.text('Deleted.'), findsOneWidget);
  });

  testWidgets('removing trusted contacts with an old sign-in asks for a new one', (tester) async {
    await makeKey(tester);
    await tap(tester, find.byType(BackButton));
    v.contacts = {'threshold': 2, 'matches_backup': true, 'contacts': [
      for (final n in VaultServer.names.entries) {'contact_id': n.key, 'display_name': n.value, 'can_help': true}]};
    await tester.pumpWidget(const SizedBox());
    await show(tester, v, VaultRecoveryScreen(keys: v.keys));
    v.fake.routes['DELETE /v1/vault/recovery/contacts'] =
      (_) => answer(401, {'detail': {'code': 'reauth_required', 'message': 'sign in again'}});
    await tap(tester, find.text('Remove'));
    await tap(tester, find.byKey(const Key('confirm-run')));
    expect(find.textContaining('changing your trusted contacts needs a fresh sign-in'), findsOneWidget);
    await tap(tester, find.text('Cancel').last);
    expect(find.text('You were not signed in again, so nothing was changed.'), findsOneWidget);
  });

  testWidgets('recovery keys are covered while the app is not in front', (tester) async {
    final text = await makeKey(tester);
    Future<void> covered(Finder f) async {
      expect(f.hitTestable(), findsOneWidget);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      await tester.pump();
      expect(f.hitTestable(), findsNothing);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.pump();
      expect(f.hitTestable(), findsOneWidget);
    }
    await covered(find.text(text));
    await tester.pumpWidget(const SizedBox());
    await show(tester, v, RestoreWithKeyScreen(keys: v.keys));
    await tester.enterText(find.byType(TextField), 'ABCD');
    await covered(find.text('ABCD'));
    check(tester.testTextInput.isVisible).isTrue(); // coming back, typing goes on
  });

  testWidgets('no unencrypted copy stays behind after saving, picking or signing out', (tester) async {
    final p = _Picker();
    final before = FilePickerPlatform.instance;
    FilePickerPlatform.instance = p;
    addTearDown(() => FilePickerPlatform.instance = before);
    const files = VaultFiles();
    check(await files.save('note.txt', utf8.encode('secret'))).isTrue();
    check(p.left).isEmpty();
    p.fails = true;
    await check(files.save('note.txt', utf8.encode('secret'))).throws<Object>();
    check(p.left).isEmpty();
    p.left['picked.txt'] = [1];
    try { await files.pick(); } on Object { /* this picker cannot pick */ }
    check(p.left).isEmpty();
    await real(tester, () => signOutAndWipe(v.services));
    check(v.files.cleared).equals(1);
    await real(tester, () => v.store.write(deviceOwnerKey, 'u1'));
    await real(tester, () => claimDeviceFor(v.services, 'u2'));
    check(v.files.cleared).equals(2);
  });
}
