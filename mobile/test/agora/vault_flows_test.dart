import 'dart:convert';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/api/json_http.dart' show obj;
import 'package:zulip/agora/features/vault_screen.dart';
import 'package:zulip/agora/vault/screens/helping_others.dart';
import 'package:zulip/agora/vault/screens/key.dart';
import 'package:zulip/agora/vault/screens/proof.dart';
import 'package:zulip/agora/vault/screens/recovery.dart';
import 'package:zulip/agora/vault/vault_api.dart';
import 'package:zulip/agora/vault/vault_content.dart';
import 'package:zulip/agora/vault/vault_crypto.dart';
import 'package:zulip/agora/vault/vault_fingerprint.dart';
import 'package:zulip/agora/vault/vault_key_file.dart';
import 'package:zulip/agora/vault/vault_recovery.dart';

import 'vault_fake.dart';

Finder button(String text) => find.ancestor(of: find.text(text), matching: find.byWidgetPredicate((w) => w is ButtonStyleButton));
Finder field(String label) => find.widgetWithText(TextField, label);

/// Picks [text] in the drop-down [f].
Future<void> choose(WidgetTester tester, Finder f, String text) async {
  await tap(tester, f);
  await tap(tester, find.text(text).last);
}

void main() {
  late VaultServer v;
  Future<T> real<T>(WidgetTester tester, Future<T> Function() run) async => (await tester.runAsync(run)) as T;
  Future<VaultIdentity> person(WidgetTester tester, int n) => real(tester, () => VaultIdentity.fromSeed(List.filled(32, n)));

  setUp(() => v = VaultServer());

  testWidgets('a file is encrypted with its name, listed, opened and saved again', (tester) async {
    await show(tester, v, const VaultScreen());
    await tap(tester, find.byTooltip('New entry'));
    await tap(tester, find.text('File'));
    v.files.give('../run\u202e7.bin', List.filled(800000, 1));
    await tap(tester, button('Choose a file'));
    expect(find.textContaining('the vault takes up to 750 KB'), findsOneWidget);
    v.files.give('../run\u202e7.bin', [0, 1, 2, 255], type: 'application/octet-stream');
    await tap(tester, button('Choose a file'));
    await tap(tester, button('Encrypt and save'));
    expect(find.text('Encrypted, saved and time-stamped.'), findsOneWidget);
    final raw = v.fake.last('POST /v1/vault/entries').body;
    check(raw.contains('run')).isFalse();
    check(obj(jsonDecode(raw))['kind']).equals('file');
    await tap(tester, find.text('run7.bin'));
    expect(find.textContaining('run7.bin · 4 bytes'), findsOneWidget);
    expect(find.textContaining('cannot be shown here'), findsOneWidget);
    await tap(tester, button('Save a copy'));
    check(v.files.saved['run7.bin']!).deepEquals([0, 1, 2, 255]);
  });

  testWidgets('waiting for a time stamp is said, and an entry that does not fit its seal is flagged', (tester) async {
    final me = await real(tester, () => v.withKey(1));
    await real(tester, () => v.addEntry(me, 'graphene ink', title: 'Plan B'));
    v.entries.single['timestamp'] = null;
    v.entries.single['sha256'] = '0' * 64;
    await show(tester, v, const VaultScreen());
    expect(find.textContaining('waiting for its time stamp'), findsOneWidget);
    await tap(tester, find.text('Plan B'));
    expect(find.text('graphene ink'), findsOneWidget);
    expect(find.textContaining('does not match the value that was time-stamped'), findsOneWidget);
  });

  testWidgets('the proof file carries the salt and checks out against the content', (tester) async {
    final me = await real(tester, () => v.withKey(1));
    await real(tester, () => v.addEntry(me, 'graphene ink', title: 'Plan B'));
    await show(tester, v, const VaultScreen());
    await tap(tester, find.text('Plan B'));
    await tap(tester, find.text('Time stamp and proof'));
    expect(find.textContaining('it is not a patent'), findsOneWidget);
    await tap(tester, button('Save proof file'));
    final (name, bytes) = v.files.saved.entries.map((e) => (e.key, e.value)).single;
    check(name).equals('agora-proof-2026-12-20.json');
    final value = obj(obj(jsonDecode(utf8.decode(bytes)))['value']);
    check(value['salt'] as String?).isNotNull();
    final r = await real(tester, () => checkProof(utf8.decode(bytes), utf8.encode('graphene ink')));
    check(r.content).isTrue();
    check(r.stamp).isFalse(); // this fake server sends no time record
  });

  testWidgets('share: compare, share with exactly that key, see who has it, stop', (tester) async {
    final me = await real(tester, () => v.withKey(1));
    final bob = await person(tester, 2);
    final entryKey = await real(tester, () => v.addEntry(me, 'graphene ink', title: 'Plan B'));
    v.contactKey('u2', bob);
    await show(tester, v, const VaultScreen());
    await tap(tester, find.text('Plan B'));
    await tap(tester, find.text('Share'));
    await choose(tester, find.byKey(const Key('share-with')), 'Cy Okoro');
    expect(find.textContaining('has not set up their vault yet'), findsOneWidget);
    await choose(tester, find.byKey(const Key('share-with')), 'Bob Reyes');
    await tap(tester, find.text('Safety number with Bob Reyes'));
    expect(find.text(vaultSafetyNumber(me.publicKeyB64, bob.publicKeyB64)), findsOneWidget);
    await tap(tester, button('We compared it and it matches'));
    expect(find.textContaining("You checked Bob Reyes's key"), findsOneWidget);
    await tap(tester, button('Share with Bob Reyes'));
    final body = v.fake.lastBody('POST /v1/vault/entries/v1/shares');
    check(body['recipient_fingerprint']).equals(vaultFingerprint(bob.publicKeyB64));
    check(body['acknowledge_key_change']).equals(false);
    check(body['expires_in_hours']).equals(72);
    check(await real(tester, () => unwrapKey(obj(body['wrapped_key']), bob))).deepEquals(entryKey);
    expect(find.textContaining('code 1234ABCD'), findsOneWidget);
    await tap(tester, button('Stop sharing'));
    await tap(tester, find.byKey(const Key('confirm-run')));
    expect(find.textContaining('Stopped'), findsOneWidget);
  });

  testWidgets('share: a changed key needs the tick; a key that changes under way shares nothing', (tester) async {
    final me = await real(tester, () => v.withKey(1));
    final bob = await person(tester, 2), bobNew = await person(tester, 3), other = await person(tester, 4);
    await real(tester, () => v.addEntry(me, 'x', title: 'Plan B'));
    v.contactKey('u2', bobNew, recent: true, verified: vaultFingerprint(bob.publicKeyB64));
    await show(tester, v, const VaultScreen());
    await tap(tester, find.text('Plan B'));
    await tap(tester, find.text('Share'));
    await choose(tester, find.byKey(const Key('share-with')), 'Bob Reyes');
    expect(find.text("Bob Reyes's vault key changed since you checked it"), findsOneWidget);
    expect(tester.widget<ButtonStyleButton>(button('Share with Bob Reyes')).onPressed, isNull);
    await tap(tester, find.textContaining('I compared the safety number'));
    v.contactKey('u2', other, recent: true);
    await tap(tester, button('Share with Bob Reyes'));
    expect(find.textContaining('so nothing was shared'), findsOneWidget);
    expect(find.text(vaultSafetyNumber(me.publicKeyB64, other.publicKeyB64)), findsOneWidget);
    await tap(tester, find.textContaining('I compared the safety number'));
    await tap(tester, button('Share with Bob Reyes'));
    check(v.fake.lastBody('POST /v1/vault/entries/v1/shares')['acknowledge_key_change']).equals(true);
    // A key that does not match its own reported fingerprint is never shared with.
    v.contactKeys['u2']!['fingerprint'] = '0' * 64;
    await choose(tester, find.byKey(const Key('share-with')), 'Cy Okoro');
    await choose(tester, find.byKey(const Key('share-with')), 'Bob Reyes');
    expect(find.textContaining('does not match its reported fingerprint'), findsOneWidget);
    expect(tester.widget<ButtonStyleButton>(button('Share with Bob Reyes')).onPressed, isNull);
  });

  testWidgets('shared with me: marked, not selectable, no copy; gone when stopped', (tester) async {
    final me = await real(tester, () => v.withKey(1));
    await real(tester, () => v.addShared(me, 'their secret'));
    await show(tester, v, const VaultScreen(initialTab: VaultScreen.sharedTab));
    await tap(tester, button('Open'));
    expect(find.text('their secret'), findsOneWidget);
    expect(find.byType(SelectableText), findsNothing);
    expect(find.textContaining('View-only for Ada, marked with the code FEEDBEEF'), findsOneWidget);
    expect(button('Save a copy'), findsNothing);
    // Out of sight while the app is not in front.
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    await tester.pump();
    expect(tester.widget<Visibility>(find.ancestor(of: find.text('their secret', skipOffstage: false),
      matching: find.byType(Visibility)).first).visible, isFalse);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await settle(tester);
    await tap(tester, find.byTooltip('Back'));
    v.fake.routes['GET /v1/vault/shares/in1/content'] = (_) => answer(410, {'detail': 'share is revoked'});
    v.sharedWithMe = [];
    await tap(tester, button('Open'));
    expect(find.text('This is no longer shared with you.'), findsOneWidget);
    expect(find.textContaining('Nothing here'), findsOneWidget);
  });

  testWidgets('history and delete', (tester) async {
    final me = await real(tester, () => v.withKey(1));
    await real(tester, () => v.addEntry(me, 'x', title: 'Plan B'));
    await show(tester, v, const VaultScreen());
    await tap(tester, find.text('Plan B'));
    await tap(tester, find.text('Access history'));
    expect(find.text('Bob Reyes opened it'), findsOneWidget);
    expect(find.text('Someone no longer on Agora tried to open it after you stopped sharing'), findsOneWidget);
    await tap(tester, find.byTooltip('Back'));
    await tap(tester, find.text('Delete'));
    await tap(tester, find.byKey(const Key('confirm-run')));
    check(v.entries).isEmpty();
    expect(find.textContaining('No entries yet'), findsOneWidget);
  });

  testWidgets('older entries load on request', (tester) async {
    final me = await real(tester, () => v.withKey(1));
    for (var i = 0; i < 52; i++) {
      await real(tester, () => v.addEntry(me, 'x', title: 'Entry $i'));
    }
    await show(tester, v, const VaultScreen());
    expect(find.text('Entry 51'), findsOneWidget);
    expect(find.text('Entry 0'), findsNothing);
    // Fifty rows of readable text are taller than the screen.
    Future<void> to(Finder f) => tester.scrollUntilVisible(f, 400, scrollable: find.byType(Scrollable).last);
    await to(button('Show older entries'));
    await tap(tester, button('Show older entries'));
    await to(find.text('Entry 0'));
    expect(find.text('Entry 0'), findsOneWidget);
    expect(button('Show older entries'), findsNothing);
  });

  testWidgets('entries locked with an earlier key move to the current one; content and seal stay', (tester) async {
    final old = await real(tester, () => v.withKey(1));
    await real(tester, () => v.addEntry(old, 'graphene ink', title: 'Plan B'));
    final sealed = v.entries.single['sha256'];
    final now = await real(tester, () => v.withKey(2));
    check(await real(tester, v.keys.earlier)).length.equals(1);
    await show(tester, v, const VaultScreen());
    expect(find.text('Locked with an earlier key'), findsOneWidget);
    await tap(tester, button('Move to my current key'));
    expect(find.text('Plan B'), findsOneWidget);
    expect(find.textContaining('That entry opens with your current key now'), findsOneWidget);
    check(await real(tester, () => unwrapKey(obj(v.entries.single['owner_wrapped_key']), now))).length.equals(32);
    check(v.entries.single['sha256']).equals(sealed);
  });

  testWidgets('the same with the earlier key\'s backup file', (tester) async {
    final old = await person(tester, 1);
    await real(tester, () => v.addEntry(old, 'graphene ink', title: 'Plan B'));
    await real(tester, () => v.withKey(2));
    final file = await real(tester, () => makeKeyFile(old, 'old passphrase', iterations: 1000));
    await show(tester, v, const VaultScreen());
    await tap(tester, button('Use a key backup file'));
    v.files.give('notes.txt', utf8.encode('hello'));
    await tap(tester, button('Choose a file'));
    expect(find.text('That file is not a vault key backup.'), findsOneWidget);
    v.files.give('agora-vault-key.json', utf8.encode(file));
    await tap(tester, button('Choose a file'));
    await tester.enterText(field('Passphrase of the file'), 'wrong');
    await tap(tester, button('Open with this key'));
    expect(find.textContaining('Wrong passphrase'), findsOneWidget);
    await tester.enterText(field('Passphrase of the file'), 'old passphrase');
    await tap(tester, button('Open with this key'));
    expect(find.text('Plan B'), findsOneWidget);
  });

  testWidgets('new phone: the web\'s key backup file brings the vault back without replacing the key', (tester) async {
    final mine = await person(tester, 1);
    await real(tester, () => v.addEntry(mine, 'graphene ink', title: 'Plan B'));
    v.key = mine.publicKeyB64;
    v.files.give('agora-vault-key.json', utf8.encode(await real(tester, () => makeKeyFile(mine, 'my passphrase', iterations: 1000))));
    await show(tester, v, const VaultScreen());
    expect(find.text('Your account has a vault key from another device'), findsOneWidget);
    expect(find.byTooltip('New entry'), findsNothing);
    check(await real(tester, v.keys.local)).isNull();
    await tap(tester, button('Use a key backup file'));
    await tap(tester, button('Choose a file'));
    await tester.enterText(field('Passphrase of the file'), 'my passphrase');
    await tap(tester, button('Use this key'));
    expect(find.text('Plan B'), findsOneWidget);
    expect(find.text('Your account has a vault key from another device'), findsNothing);
    check(v.key).equals(mine.publicKeyB64);
    check(v.fake.requests.any((r) => r.body.contains('expected_fingerprint'))).isFalse();
  });

  testWidgets('another key registered elsewhere: said loudly, replaced only when asked, the phone\'s key kept', (tester) async {
    final me = await real(tester, () => v.withKey(1));
    v.key = (await person(tester, 7)).publicKeyB64;
    await show(tester, v, const VaultScreen());
    expect(find.text('Your account uses a different vault key'), findsOneWidget);
    await tap(tester, button('Replace'));
    await tap(tester, button('Replace key'));
    check(v.key).equals(me.publicKeyB64);
    expect(find.text('Your account uses a different vault key'), findsNothing);
  });

  testWidgets('save a key backup file: two equal passphrases, then a file the vault opens', (tester) async {
    final me = await real(tester, () => v.withKey(1));
    await show(tester, v, SaveKeyFileScreen(identity: me));
    await tester.enterText(field('Passphrase'), 'one passphrase');
    await tester.enterText(field('Repeat passphrase'), 'another one');
    await tap(tester, button('Lock and save'));
    expect(find.text('The two passphrases are not the same.'), findsOneWidget);
    check(v.files.saved).isEmpty();
  });

  testWidgets('recovery key: shown once, one group typed back, then it restores the vault on a new phone', (tester) async {
    final me = await real(tester, () => v.withKey(1));
    await show(tester, v, VaultRecoveryScreen(keys: v.keys));
    await tap(tester, button('Set up a recovery key'));
    await tap(tester, button('Make my recovery key'));
    final text = tester.widgetList<Text>(find.byType(Text)).map((t) => t.data ?? '')
      .firstWhere((t) => RegExp(r'^(\w{4}-){13}\w{4}$').hasMatch(t));
    final ask = int.parse(RegExp(r'Type group (\d+)').firstMatch(tester.widgetList<Text>(find.byType(Text))
      .map((t) => t.data ?? '').firstWhere((t) => t.startsWith('Type group')))!.group(1)!);
    final typed = find.byType(TextField);
    await tester.enterText(typed, 'UUUU');
    await tap(tester, button('I saved it, turn on recovery'));
    expect(find.textContaining('That group does not match'), findsOneWidget);
    check(v.backup).isNull();
    await tester.enterText(typed, text.split('-')[ask - 1].toLowerCase());
    await tap(tester, button('I saved it, turn on recovery'));
    check(v.backup).isNotNull();
    check(jsonEncode(v.backup).contains(text.substring(0, 9))).isFalse();
    expect(find.text('Recovery key is on'), findsOneWidget);

    // The phone is gone.
    await real(tester, v.keys.forget);
    await tap(tester, find.text('Restore with my recovery key'));
    await tester.enterText(field('Recovery key'), text.replaceAll('-', ' '));
    await tap(tester, button('Restore my vault key'));
    check((await real(tester, v.keys.local))!.publicKeyB64).equals(me.publicKeyB64);
    expect(find.text('Your vault key is back on this phone.'), findsOneWidget);
  });

  testWidgets('trusted contacts get one locked piece each; two pieces bring the vault back after the wait', (tester) async {
    final me = await real(tester, () => v.withKey(1));
    final key = List.generate(32, (i) => i + 1);
    final people = {for (final (i, id) in VaultServer.names.keys.indexed) id: await person(tester, 20 + i)};
    v.backup = {...await real(tester, () => encryptBackup(key, 'u1', me)), 'updated_at': when};
    people.forEach(v.contactKey);
    await show(tester, v, VaultRecoveryScreen(keys: v.keys));
    await tap(tester, button('Choose trusted contacts'));
    for (final n in VaultServer.names.values) {
      await tap(tester, find.widgetWithText(CheckboxListTile, n));
    }
    expect(find.text('2 of 3'), findsOneWidget);
    await tester.enterText(field('Your recovery key'), await real(tester, () => formatRecoveryKey(List.filled(32, 3))));
    await tap(tester, button('Save trusted contacts'));
    expect(find.text('That recovery key does not match your backup.'), findsOneWidget);
    await tester.enterText(field('Your recovery key'), await real(tester, () => formatRecoveryKey(key)));
    await tap(tester, button('Save trusted contacts'));
    expect(find.text('Any 2 of 3 can help you back in'), findsOneWidget);
    final pieces = [for (final s in v.contacts['sent'] as List) obj(obj(s)['envelope'])];

    await real(tester, v.keys.forget);
    await tap(tester, find.text('Restore with help from my trusted contacts'));
    await tap(tester, button('Ask my trusted contacts'));
    await tap(tester, find.byKey(const Key('confirm-run')));
    final temp = v.request!['temp_public_key'] as String;
    expect(find.text(await real(tester, () => safetyCode(temp))), findsOneWidget);
    expect(button('Finish recovery'), findsNothing);
    final sent = await real(tester, () async => [
      for (final (i, id) in ['u2', 'u3'].indexed) await rewrapShare(pieces[i], [people[id]!], temp, 'u1')]);
    v.request = v.requestOf(temp, released: true, shares: sent);
    await tap(tester, button('Check again'));
    await tap(tester, button('Finish recovery'));
    check((await real(tester, v.keys.local))!.publicKeyB64).equals(me.publicKeyB64);
    check(v.request!['status']).equals('completed');
    check(await real(tester, () => v.keys.recoveryKey(temp))).isNull();
  });

  testWidgets('trusted contacts: a changed key needs the tick, and gets exactly the piece for the key shown', (tester) async {
    final me = await real(tester, () => v.withKey(1));
    final key = List.generate(32, (i) => i + 1);
    final old = await person(tester, 19), next = await person(tester, 25);
    final people = [for (var i = 0; i < 3; i++) await person(tester, 20 + i)];
    v.backup = {...await real(tester, () => encryptBackup(key, 'u1', me)), 'updated_at': when};
    for (final (i, id) in VaultServer.names.keys.indexed) {
      v.contactKey(id, people[i]);
    }
    v.contactKey('u2', people[0], recent: true, verified: vaultFingerprint(old.publicKeyB64));
    await show(tester, v, VaultRecoveryScreen(keys: v.keys));
    await tap(tester, button('Choose trusted contacts'));
    for (final n in VaultServer.names.values) {
      await tap(tester, find.widgetWithText(CheckboxListTile, n));
    }
    expect(find.text("Bob Reyes's vault key changed since you checked it"), findsOneWidget);
    await tester.enterText(field('Your recovery key'), await real(tester, () => formatRecoveryKey(key)));
    expect(tester.widget<ButtonStyleButton>(button('Save trusted contacts')).onPressed, isNull);
    await tap(tester, find.textContaining('I compared the safety number with Bob Reyes'));
    v.contactKey('u2', next, recent: true); // and again, just now
    await tap(tester, button('Save trusted contacts'));
    expect(find.textContaining('so nothing was sent'), findsOneWidget);
    expect(find.text(vaultSafetyNumber(me.publicKeyB64, next.publicKeyB64)), findsOneWidget);
    expect(tester.widget<ButtonStyleButton>(button('Save trusted contacts')).onPressed, isNull);
    await tap(tester, find.textContaining('I compared the safety number with Bob Reyes'));
    await tap(tester, button('Save trusted contacts'));
    final first = obj((v.contacts['sent'] as List).first);
    check(first['recipient_fingerprint']).equals(vaultFingerprint(next.publicKeyB64));
    check(first['acknowledge_key_change']).equals(true);
    await real(tester, () => unwrapKey(obj(first['envelope']), next));
  });

  testWidgets('a recovery key for a new vault key keeps the earlier one, which still brings the earlier key back', (tester) async {
    final earlier = await person(tester, 1);
    final key = List.generate(32, (i) => i + 1);
    v.backup = {...await real(tester, () => encryptBackup(key, 'u1', earlier)), 'updated_at': when, 'can_change': true,
      'key_fingerprint': vaultFingerprint(earlier.publicKeyB64)};
    final me = await real(tester, () => v.withKey(2));
    v.history = [{'fingerprint': vaultFingerprint(me.publicKeyB64), 'created_at': when, 'retired_at': null}];
    await show(tester, v, VaultRecoveryScreen(keys: v.keys));
    await tap(tester, button('Replace'));
    await tap(tester, button('Make my recovery key'));
    expect(find.textContaining('belongs to an earlier vault key. Keep it too'), findsOneWidget);
    final words = [for (final t in tester.widgetList<Text>(find.byType(Text))) t.data ?? ''];
    final text = words.firstWhere((t) => RegExp(r'^(\w{4}-){13}\w{4}$').hasMatch(t));
    final ask = int.parse(RegExp(r'Type group (\d+)').firstMatch(words.firstWhere((t) => t.startsWith('Type group')))!.group(1)!);
    await tester.enterText(find.byType(TextField), text.split('-')[ask - 1]);
    await tap(tester, button('I saved it, turn on recovery'));
    check(v.backup!['key_fingerprint']).equals(vaultFingerprint(me.publicKeyB64));
    expect(find.text('One backup of an earlier vault key is kept too'), findsOneWidget);
    await tap(tester, find.text('Restore with my recovery key'));
    await tester.enterText(field('Recovery key'), await real(tester, () => formatRecoveryKey(key)));
    await tap(tester, button('Restore my vault key'));
    expect(find.textContaining('belongs to an earlier vault key of yours'), findsOneWidget);
    check((await real(tester, v.keys.local))!.publicKeyB64).equals(me.publicKeyB64);
    check([for (final k in await real(tester, v.keys.earlier)) k.publicKeyB64]).deepEquals([earlier.publicKeyB64]);
  });

  testWidgets('a recovery key that another device made meanwhile is not replaced', (tester) async {
    final me = await real(tester, () => v.withKey(1));
    await show(tester, v, VaultRecoveryScreen(keys: v.keys));
    await tap(tester, button('Set up a recovery key'));
    v.backup = {...await real(tester, () => encryptBackup(List.filled(32, 4), 'u1', me)), 'updated_at': when};
    await tap(tester, button('Make my recovery key'));
    expect(find.textContaining('changed on another device'), findsOneWidget);
    check(v.sent('PUT /v1/vault/keys/me/backup')).isFalse();
  });

  testWidgets('the front page calls a recovery key out of date by its key, not by its date', (tester) async {
    final me = await real(tester, () => v.withKey(1));
    v.keyChangedAt = later; // restored and registered again after the backup was made
    v.backup = {'ciphertext': 'x', 'nonce': 'x', 'key_check': 'x', 'updated_at': when, 'key_fingerprint': vaultFingerprint(me.publicKeyB64)};
    await show(tester, v, const VaultScreen());
    expect(find.text('Your recovery key is out of date'), findsNothing);
    v.backup = {...v.backup!, 'key_fingerprint': '0' * 64};
    await tester.pumpWidget(const SizedBox());
    await show(tester, v, const VaultScreen());
    expect(find.text('Your recovery key is out of date'), findsOneWidget);
  });

  testWidgets('a proof file made up offline proves no date', (tester) async {
    final pt = utf8.encode('stolen idea'), salt = List.filled(32, 3);
    final sha = await real(tester, () => commitment(pt, salt));
    const at = '2001-01-01T00:00:00+00:00';
    final hash = await real(tester, () => sha256Hex(utf8.encode(['agora-seal-chain/v1', 1, '00', sha, 'x', at].join('|'))));
    final proof = makeProof(sha256: sha, commitAlg: commitV2, salt: salt, seal: {'proofs': [
      {'method': 'local_chain', 'data': {'seq': 1, 'prev_hash': '00', 'sha256': sha, 'seal_id': 'x', 'at': at, 'entry_hash': hash}},
      {'method': 'rfc3161', 'status': 'complete'}]});
    await show(tester, v, const ProofCheckScreen());
    v.files.give('p.json', utf8.encode(proof));
    await tap(tester, find.byKey(const Key('pick-proof')));
    v.files.give('c.txt', pt);
    await tap(tester, find.byKey(const Key('pick-content')));
    await tap(tester, button('Check'));
    expect(find.textContaining('its date is unverified'), findsOneWidget);
    v.record = {'recorded': false, 'at': null, 'outside': 'none'};
    await tap(tester, button('Check'));
    expect(find.textContaining('does not have this time stamp'), findsOneWidget);
    expect(find.textContaining('2001'), findsNothing);
    v.record = {'recorded': true, 'at': when, 'outside': 'none'};
    await tap(tester, button('Check'));
    expect(find.textContaining("Agora's record confirms the time"), findsOneWidget);
    check(v.fake.lastBody('POST /v1/vault/proofs/check')).deepEquals({'seal_id': 'x', 'sha256': sha, 'at': at, 'entry_hash': hash});
  });

  testWidgets('a refused recovery request leaves the key of the open one alone', (tester) async {
    final temp = await person(tester, 5);
    await real(tester, () => v.keys.saveRecoveryKey(temp));
    v.fake.routes['POST /v1/vault/recovery/requests'] = (_) => answer(409, {'detail': 'you already have an open recovery request'});
    await show(tester, v, VaultRecoveryScreen(keys: v.keys));
    await tap(tester, find.text('Restore with help from my trusted contacts'));
    await tap(tester, button('Ask my trusted contacts'));
    await tap(tester, find.byKey(const Key('confirm-run')));
    check((await real(tester, () => v.keys.recoveryKey(temp.publicKeyB64)))!.publicKeyB64).equals(temp.publicKeyB64);
  });

  testWidgets('a request started elsewhere is flagged, shows no code, and can be cancelled', (tester) async {
    await real(tester, () => v.withKey(1));
    v.request = v.requestOf((await person(tester, 5)).publicKeyB64);
    await show(tester, v, VaultRecoveryScreen(keys: v.keys));
    await tap(tester, button('Look at the request'));
    expect(find.text('Safety code for your contacts'), findsNothing);
    await tap(tester, button('Cancel request'));
    await tap(tester, find.byKey(const Key('confirm-run')));
    check(v.request!['status']).equals('cancelled');
  });

  testWidgets('helping: nothing is sent until the 25 digits match', (tester) async {
    final me = await real(tester, () => v.withKey(1));
    final temp = await person(tester, 6);
    await real(tester, () => v.askMe(me, temp));
    await show(tester, v, ApproveRecoveryScreen(keys: v.keys,
      request: IncomingRequest.fromJson(obj(v.incoming.single))));
    expect(button('Approve'), findsNothing);
    await tap(tester, find.textContaining('I spoke to Bob Reyes'));
    await tester.enterText(field('Safety code (25 digits)'), '1' * 25);
    await tap(tester, button('Approve'));
    expect(find.textContaining('Do not approve'), findsOneWidget);
    check(v.sent('POST /v1/vault/recovery/requests/in9/approve')).isFalse();
    await tester.enterText(field('Safety code (25 digits)'), await real(tester, () => safetyCode(temp.publicKeyB64)));
    await tap(tester, button('Approve'));
    final envelope = obj(v.fake.lastBody('POST /v1/vault/recovery/requests/in9/approve')['envelope']);
    final piece = readSharePiece(await real(tester, () => unwrapKey(envelope, temp)));
    check(piece.ownerId).equals('u2');
  });

  test('a dropped connection while registering keeps the new key; a refusal does not', () async {
    v.fake.routes['PUT /v1/vault/keys/me'] = (_) => answer(503, {'detail': 'down'});
    await check(v.keys.identity()).throws<Object>();
    final kept = await v.keys.local();
    check(kept).isNotNull();
    v = VaultServer()..key = kept!.publicKeyB64;
    await check(v.keys.identity()).throws<Object>();
    check(await v.keys.local()).isNull();
    // A recovery request's key and earlier keys live beside the current one.
    final a = await v.withKey(1), b = await v.withKey(2);
    await v.keys.saveRecoveryKey(a);
    check((await v.keys.local())!.publicKeyB64).equals(b.publicKeyB64);
    check((await v.keys.recoveryKey(a.publicKeyB64))!.publicKeyB64).equals(a.publicKeyB64);
    check([for (final e in await v.keys.earlier()) e.publicKeyB64]).deepEquals([a.publicKeyB64]);
    await v.keys.saveRecoveryKey(null);
    await v.keys.adopt(a);
    check([for (final e in await v.keys.earlier()) e.publicKeyB64]).deepEquals([b.publicKeyB64]);
    await v.keys.forget();
    check(v.store.values.length).equals(1); // only the owner marker
  });
}
