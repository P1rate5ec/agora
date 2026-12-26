/// The phone's screens for secure messages, driven as a member would, against other phones with real keys.
library;

import 'dart:io' show SocketException;

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/api/json_http.dart' show objList, obj;
import 'package:zulip/agora/securemsg/base.dart' show utf8Bytes;
import 'package:zulip/agora/securemsg/kdf.dart';
import 'package:zulip/agora/securemsg/trust.dart' show ContactStatus;
import 'package:zulip/agora/securemsg/ui/settings.dart';
import 'package:zulip/agora/securemsg/ui/setup.dart';

import 'fake_server.dart';
import 'ui_helpers.dart';

final _send = find.widgetWithText(FilledButton, 'Send encrypted');
bool _on(WidgetTester t, Finder f) => t.widget<ButtonStyleButton>(f).onPressed != null;

void main() {
  testWidgets('set up, write to a connection, and read the answer', (tester) async {
    final w = SecureWorld(tester), bob = await w.member('u_bob'), mine = w.phone('u_alice');
    await w.open(mine);
    await w.until(find.text('Make new keys'));
    expect(says('not yet checked by outside security experts'), findsOneWidget);
    await w.type(k('setup-name'), 'My phone');
    await w.tap(k('setup-go'));
    await w.until(find.text('No secure conversations on this phone yet.'));
    expect(w.server.live('u_alice').single['name'], 'My phone');

    await w.tap(k('secure-new'));
    await w.tap(k('person-u_bob'));
    await w.tap(k('start'));
    await w.until(says('Only you and Bob'));
    expect(_on(tester, _send), isFalse, reason: 'nothing written yet');
    await w.type(k('secure-body'), 'soil data is in');
    await w.tap(_send);
    await w.until(find.text('soil data is in'));
    await w.until(says('Sent'));
    expect(tester.widget<TextField>(k('secure-body')).controller!.text, '');

    await w.back();
    await w.until(find.text('You: soil data is in'));
    await w.real(() async {
      await bob.sync();
      await bob.send('d:u_alice', 'thank you');
    });
    expect(await w.real(() => texts(bob, 'd:u_alice')), ['soil data is in', 'thank you']);
    await tester.pump(const Duration(seconds: 31)); // the regular check
    await w.until(find.text('thank you'));
    expect(find.text('1'), findsOneWidget);
    await w.tap(find.text('thank you'));
    await w.until(find.text('soil data is in'));
    await w.back();
    await w.gone(find.text('1'));
  });

  testWidgets('a changed key stops sending in the conversation until the member decides', (tester) async {
    final w = SecureWorld(tester), bob = await w.member('u_bob'), mine = w.phone('u_alice');
    final a = await w.real(mine.setUp);
    await w.real(() async => a.send(await direct(a, 'u_bob'), 'one'));
    // Another device appears for Bob that none of his devices approved.
    final other = await w.real(w.phone('u_bob').setUp);
    w.server.devices.firstWhere((d) => d['device_id'] == other.state.deviceId)['state'] = 'active';
    await w.open(mine);
    await w.tap(find.text('You: one'));
    await w.until(says('Nothing is sent to Bob'));
    expect(says('no device you know has approved'), findsOneWidget);
    expect(tester.widget<TextField>(k('secure-body')).enabled, isFalse);
    await w.tap(k('refuse-keys'));
    await w.gone(says('Nothing is sent to Bob'));
    final d = mine.session.device!;
    expect(trustedOf(d, 'u_bob'), [bob.state.fpr]);
    await w.type(k('secure-body'), 'two');
    await w.tap(_send);
    await w.until(find.text('two'));
    await w.until(find.textContaining('Sent'));
    expect((await w.real(other.sync)).received, 0);
    expect((await w.real(bob.sync)).received, 2);
  });

  testWidgets('for someone verified, accepting needs the number compared again', (tester) async {
    final w = SecureWorld(tester), mine = w.phone('u_alice');
    await w.member('u_bob');
    await w.real(() async => (await mine.setUp()).openDirect('u_bob', 'Bob Example'));
    await w.open(mine);
    await w.tap(find.text('Bob Example'));
    await w.until(says('Not verified yet'));
    await w.tap(k('secure-details'));
    await w.tap(k('mark-verified'));
    await w.until(k('clear-verify'));
    await w.back();
    await w.until(says('Verified'));
    await w.back();
    final other = await w.real(w.phone('u_bob').setUp);
    w.server.devices.firstWhere((d) => d['device_id'] == other.state.deviceId)['state'] = 'active';
    await w.tap(find.text('Bob Example'));
    await w.until(says('You had verified Bob'));
    expect(k('accept-keys'), findsNothing);
    await w.tap(k('compare'));
    expect(find.bySemanticsLabel(RegExp('Safety number: ([0-9]{5} ?){12}')), findsOneWidget);
    await w.tap(k('numbers-match'));
    await w.gone(says('You had verified Bob'));
    expect(mine.session.device!.contact('u_bob').status, ContactStatus.verified);
    expect(trustedOf(mine.session.device!, 'u_bob'), hasLength(2));
  });

  testWidgets('a second phone waits, and is approved after comparing the fingerprint', (tester) async {
    final w = SecureWorld(tester), first = w.phone('u_alice'), second = w.phone('u_alice');
    await w.real(() => first.setUp('Old phone'));
    await w.open(second);
    await w.tap(k('setup-go'));
    await w.until(find.text('One more step: approve this phone'));
    final fpr = second.session.device!.state.fpr;
    await w.open(first);
    await w.tap(k('secure-new-devices'));
    await w.until(k('approve'));
    final shown = '${fpr.substring(0, 4)} ${fpr.substring(4, 8)}';
    expect(find.textContaining(RegExp(shown, caseSensitive: false)), findsOneWidget);
    await w.tap(k('approve'));
    expect(find.text('Is the fingerprint the same on both screens?'), findsOneWidget);
    await w.tap(k('confirm-run'));
    await w.until(says('can now read your new messages'));
    await w.open(second);
    await w.until(find.text('No secure conversations on this phone yet.'));
  });

  testWidgets('without the other devices a phone can start over: a fresh sign-in, then the wait', (tester) async {
    final w = SecureWorld(tester), first = w.phone('u_alice'), second = w.phone('u_alice');
    await w.real(first.setUp);
    w.server.needsFreshSignIn = true;
    await w.open(second);
    await w.tap(k('setup-go'));
    await w.until(k('reauth-go'));
    // The browser comes back with the same member and a fresh sign-in.
    w.backend.on('GET /v1/account/me', {'user_id': 'u_alice'});
    w.server.needsFreshSignIn = false;
    await w.tap(k('reauth-go'));
    expect(w.tokens.freshSignIns, 1);
    await w.until(k('recover'));
    w.server.needsFreshSignIn = true;
    await w.tap(k('recover'));
    await w.tap(k('confirm-run'));
    await w.until(k('reauth-go'));
    w.server.needsFreshSignIn = false;
    await w.tap(k('reauth-go'));
    await w.until(says('This phone takes over on'));
    w.server.devices.last['recovery_ready_at'] = '2026-01-01T00:00:00+00:00';
    await tester.pump(const Duration(seconds: 11));
    await w.tap(k('take-over'));
    await w.until(find.text('No secure conversations on this phone yet.'));
    expect(w.server.live('u_alice').single['device_id'], second.session.device!.state.deviceId);
  });

  testWidgets('messages kept aside: said so, reviewed, then readable', (tester) async {
    final w = SecureWorld(tester), mine = w.phone('u_alice');
    await w.member('u_bob');
    await w.real(() async {
      final a = await mine.setUp();
      await a.send(await direct(a, 'u_bob'), 'one');
    });
    final other = await w.real(w.phone('u_bob').setUp);
    w.server.devices.firstWhere((d) => d['device_id'] == other.state.deviceId)['state'] = 'active';
    await w.real(() async => other.send(await direct(other, 'u_alice'), 'from my new phone'));
    await w.open(mine);
    await w.tap(k('secure-held'));
    await w.until(says('said to be from Bob'));
    expect(find.text('from my new phone'), findsNothing);
    await w.tap(find.text('Review the keys'));
    await w.tap(k('accept-keys'));
    await w.tap(k('confirm-run'));
    await w.until(find.text('from my new phone'));
  });

  testWidgets('a group: invited, joined, written to, a new member included, left', (tester) async {
    final w = SecureWorld(tester), bob = await w.member('u_bob'), mine = w.phone('u_alice');
    await w.member('u_carol');
    await w.member('u_mallory');
    await w.real(mine.setUp);
    final g = await w.real(() => bob.startGroup(['u_alice', 'u_carol'], 'Soil lab'));
    await w.open(mine);
    await w.until(says('invites you to a group'));
    await w.tap(find.text('Join'));
    await w.until(says('3 people'));
    await w.type(k('secure-body'), 'hello lab');
    await w.tap(_send);
    await w.until(says('Sent'));
    await w.real(bob.sync);
    expect(await w.real(() => texts(bob, g.thread)), ['hello lab']);
    await w.real(() => bob.changeMember(g.thread, 'invite', 'u_mallory'));
    await w.real(() => w.server.handle('POST', '/groups/accept', {'conv': g.conv}, 'u_mallory'));
    await w.back();
    await tester.pump(const Duration(seconds: 31));
    await w.tap(says('Keys or people changed'));
    await w.until(says('now in this group'));
    expect(tester.widget<TextField>(k('secure-body')).enabled, isFalse);
    await w.tap(k('accept-members'));
    await w.until(says('4 people'));
    await w.tap(k('secure-details'));
    await w.tap(k('leave'));
    await w.tap(k('confirm-run'));
    await w.back();
    await w.until(find.text('You are not in this group any more'));
    expect(k('secure-body'), findsNothing);
    expect(find.text('hello lab'), findsOneWidget);
  });

  testWidgets('details: disappearing time, report only what is ticked, block, delete', (tester) async {
    final w = SecureWorld(tester), bob = await w.member('u_bob'), mine = w.phone('u_alice');
    await w.real(() async {
      final a = await mine.setUp();
      await a.send(await direct(a, 'u_bob'), 'hi');
      await bob.sync();
      await bob.send('d:u_alice', 'first bad thing');
      await bob.send('d:u_alice', 'second bad thing');
    });
    w.backend.on('POST /v1/moderation/blocks/u_bob', <String, Object?>{});
    await w.open(mine);
    await w.tap(find.text('second bad thing'));
    await w.tap(k('secure-details'));
    await w.tap(find.text('Keep'));
    expect(find.text('30 days'), findsNothing, reason: 'Agora keeps a waiting message 14 days');
    await w.tap(find.text('1 hour').last);
    await w.wait(() => mine.session.device!.conversation('d:u_bob')!.ttl == 3600);

    await w.tap(k('report'));
    await w.until(find.text('first bad thing'));
    await w.tap(find.text('first bad thing'));
    await w.tap(k('report-send'));
    await w.until(says('Report sent'));
    expect([for (final m in objList(obj(w.server.reports.single)['messages'])) m['body']], ['first bad thing']);

    await w.tap(k('block'));
    await w.tap(k('confirm-run'));
    await w.wait(() => w.backend.requests.any((r) => r.url.path == '/v1/moderation/blocks/u_bob'));
    await tester.pump(const Duration(seconds: 5)); // the note at the bottom goes
    await tester.pump(const Duration(seconds: 1));
    await w.tap(k('delete-conversation'));
    await w.tap(k('confirm-run'));
    await w.until(find.text('No secure conversations on this phone yet.'));
  });

  testWidgets('a message that could not be sent says why and can be tried again or deleted', (tester) async {
    final w = SecureWorld(tester), bob = await w.member('u_bob'), mine = w.phone('u_alice');
    await w.real(() async => (await mine.setUp()).openDirect('u_bob', 'Bob Example'));
    await w.open(mine);
    await w.tap(find.text('Bob Example'));
    await w.until(says('Not verified yet'));
    w.server.before = (user, path) => user == 'u_alice' && path == '/messages' ? throw const SocketException('down') : null;
    await w.type(k('secure-body'), 'lost?');
    await w.tap(_send);
    await w.until(find.text('Try again'));
    expect(says('Not sent.'), findsOneWidget);
    w.server.before = null;
    await w.tap(find.text('Try again'));
    await w.until(says('Sent'));
    expect(find.text('Try again'), findsNothing);
    await w.real(bob.sync);
    expect(await w.real(() => texts(bob, 'd:u_alice')), ['lost?']);
    // Long press: copy, or delete from this phone.
    await tester.longPress(find.text('lost?'));
    await w.tap(find.text('Delete from this phone'));
    await w.tap(k('confirm-run'));
    await w.gone(find.text('lost?'));
  });

  testWidgets('backup file: a weak passphrase is refused; the file brings everything back on a new phone', (tester) async {
    final w = SecureWorld(tester), mine = w.phone('u_alice');
    await w.member('u_bob');
    await w.real(() async {
      final a = await mine.setUp();
      await a.send(await direct(a, 'u_bob'), 'keep me');
    });
    final files = <String, String>{};
    final (save, pick) = (saveBackup, pickBackup);
    addTearDown(() { saveBackup = save; pickBackup = pick; });
    saveBackup = (name, text, _) async {
      files[name] = text;
      return true;
    };
    await w.open(mine, size: const Size(400, 1400));
    await w.tap(k('secure-menu'));
    await w.tap(find.text('Backup and settings'));
    await w.type(k('pass-1'), 'aaaaaaaaaaaa');
    await w.type(k('pass-2'), 'aaaaaaaaaaaa');
    await w.tap(find.text('Make a backup file'));
    expect(find.text('This passphrase is easy to guess. Add more words.'), findsOneWidget);
    await w.tap(find.text('Make one for me'));
    final pass = tester.widget<TextField>(find.descendant(of: k('pass-1'), matching: find.byType(TextField))).controller!.text;
    expect(strengthOf(pass), Strength.strong);
    await w.tap(find.text('Make a backup file'));
    await w.until(says('Backup made.'), seconds: 240);
    expect(files.keys.single, matches(r'^agora-secure-messages-\d{4}-\d\d-\d\d\.agorabackup$'));
    expect(files.values.single, isNot(contains('keep me')));

    final fresh = w.phone('u_alice');
    pickBackup = () async => (name: 'a.agorabackup', bytes: Uint8List.fromList(utf8Bytes(files.values.single)));
    await w.open(fresh, size: const Size(400, 1400));
    await w.tap(k('setup-restore'));
    await w.tap(k('setup-go'));
    expect(find.text('Choose your backup file first.'), findsOneWidget);
    await w.tap(k('setup-file'));
    await w.until(find.text('File: a.agorabackup'));
    await w.type(k('setup-pass'), 'not the passphrase');
    await w.tap(k('setup-go'));
    await w.until(says("not this backup's passphrase"), seconds: 240);
    await w.type(k('setup-pass'), pass);
    await w.tap(k('setup-go'));
    await w.until(find.text('You: keep me'), seconds: 240);
  }, timeout: const Timeout(Duration(minutes: 15)));

  testWidgets('removed from the account: read only, and erasable', (tester) async {
    final w = SecureWorld(tester), mine = w.phone('u_alice');
    await w.member('u_bob');
    final a = await w.real(mine.setUp);
    await w.real(() async {
      await a.send(await direct(a, 'u_bob'), 'old');
      await w.server.handle('DELETE', '/devices/${a.state.deviceId}', {}, 'u_alice');
    });
    await w.open(mine);
    await w.until(find.text('This phone was removed from your account'));
    expect(k('secure-new'), findsNothing);
    expect(find.text('You: old'), findsOneWidget);
    await w.tap(k('erase-removed'));
    await w.tap(k('confirm-run'));
    await w.until(find.text('Make new keys'));
    expect(await w.real(() => mine.session.isSetUp('u_alice')), isFalse);
    expect(await mine.keys.keys(), isNot(contains(startsWith('agora.securemsg'))));
  });

  testWidgets('the key is gone from the keychain: says so, asks before deleting, starts again', (tester) async {
    final w = SecureWorld(tester), mine = w.phone('u_alice');
    await w.real(mine.setUp);
    mine.session.close();
    await mine.keys.delete('agora.securemsg.key.u_alice');
    await w.open(mine);
    await w.until(find.text('The messages here cannot be opened'));
    await w.tap(k('setup-go'));
    expect(find.text(eraseDamagedText), findsOneWidget);
    await w.tap(k('confirm-run'));
    await w.until(find.text('One more step: approve this phone'));
  });

  testWidgets('covered in the app switcher; closed when the last screen goes', (tester) async {
    final w = SecureWorld(tester), mine = w.phone('u_alice');
    await w.member('u_bob');
    await w.real(() async {
      final a = await mine.setUp();
      await a.send(await direct(a, 'u_bob'), 'private words');
    });
    await w.open(mine);
    await w.tap(find.text('You: private words'));
    await w.until(find.text('private words'));
    expect(k('secure-cover'), findsNothing);
    await w.lifecycle(AppLifecycleState.inactive);
    expect(k('secure-cover'), findsWidgets);
    await w.lifecycle(AppLifecycleState.resumed);
    expect(k('secure-cover'), findsNothing);
    final open = mine.session.device!;
    await tester.pumpWidget(const SizedBox());
    expect((open.isGone, mine.session.device), (true, null));
  });

  testWidgets('without a connection what is here can be read, and that is said quietly', (tester) async {
    final w = SecureWorld(tester), mine = w.phone('u_alice');
    await w.member('u_bob');
    await w.real(() async {
      final a = await mine.setUp();
      await a.send(await direct(a, 'u_bob'), 'already here');
    });
    w.server.before = (_, _) => throw const SocketException('down');
    await w.open(mine);
    await w.until(says('No connection to Agora'));
    await w.tap(find.text('You: already here'));
    await w.until(find.text('already here'));
    expect(says('Could not look up keys just now'), findsOneWidget);
  });

  testWidgets('switched off by Agora: no screen, no request', (tester) async {
    final w = SecureWorld(tester);
    w.backend.on('GET /v1/features', {'modules': <String, Object?>{}});
    await w.open(w.phone('u_alice'));
    await w.until(find.text('Secure messages are not available right now.'));
  });

  test('defaults for the name of the phone', () => expect(defaultDeviceName(), isNotEmpty));
}
