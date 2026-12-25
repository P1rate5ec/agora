/// Pinning, replay, forgery, devices, groups and storage, as on the web (web/src/lib/securemsg/__tests__), with
/// several phones on one fake server that can turn hostile.
library;

import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:sqlite3/sqlite3.dart';
import 'package:zulip/agora/api/json_http.dart';
import 'package:zulip/agora/securemsg/base.dart';
import 'package:zulip/agora/securemsg/client.dart';
import 'package:zulip/agora/securemsg/envelope.dart';
import 'package:zulip/agora/securemsg/models.dart';
import 'package:zulip/agora/securemsg/trust.dart';
import 'package:zulip/agora/securemsg/vault.dart';

import 'fake_server.dart';

Matcher refusal(String code) => throwsA(isA<SecureError>().having((e) => e.code, 'code', code));
Matcher refusalSaying(String text) => throwsA(isA<SecureError>().having((e) => e.message, 'message', contains(text)));

void main() {
  late FakeSecureServer s;
  final phones = <FakePhone>[];
  FakePhone phone(String user) {
    final p = FakePhone(s, user);
    phones.add(p);
    return p;
  }
  Future<SecureDevice> member(String user) => phone(user).setUp();
  Json deviceOf(String user) => s.devices.firstWhere((d) => d['user_id'] == user && d['state'] == 'active');
  /// The server lists [by]'s key as [victim]'s.
  void swapKey(String victim, SecureDevice by) => deviceOf(victim)..['openpgp_key'] = by.state.publicKey..['fingerprint'] = by.state.fpr;

  setUp(() => s = FakeSecureServer());
  tearDown(() {
    for (final p in phones) {
      p.throwAway();
    }
    phones.clear();
  });

  group('one-to-one', () {
    test('two phones write to each other; the server only holds public keys and sealed text', () async {
      final a = await member('u_alice'), b = await member('u_bob');
      final t = await direct(a, 'u_bob');
      final sent = await a.send(t, 'draft theorem 4, page 14');
      expect(sent.status, 'sent');
      final wire = jsonEncode([s.mail, s.devices]);
      expect(wire, isNot(contains('theorem')));
      expect(wire, isNot(contains('PRIVATE KEY')));
      final r = await b.sync();
      expect('${(r.received, r.held, r.rejected)}', '${(1, 0, <String, int>{})}');
      expect(s.mail, isEmpty);
      final back = b.conversations().single;
      expect((back.thread, back.unread, b.title(back)), ('d:u_alice', 1, 'Alice Example'));
      await b.send(back.thread, 'looks right');
      await a.sync();
      expect(await texts(a, t), ['draft theorem 4, page 14', 'looks right']);
      // Still there after the app was closed.
      final again = (await phones.first.restart())!;
      expect(await texts(again, t), ['draft theorem 4, page 14', 'looks right']);
    });

    test('the same safety number on both phones; verified only after comparing', () async {
      final a = await member('u_alice'), b = await member('u_bob');
      await a.check(['u_bob']);
      await b.check(['u_alice']);
      final c = a.contact('u_bob');
      expect(c.safetyNumber, matches(RegExp(r'^(\d{5} ){11}\d{5}$')));
      expect(c.safetyNumber, b.contact('u_alice').safetyNumber);
      expect(c.status, ContactStatus.unverified);
      await a.verify('u_bob', trustedOf(a, 'u_bob'));
      expect(a.contact('u_bob').status, ContactStatus.verified);
      await expectLater(a.verify('u_bob', ['OLD']), refusal('keys_changed'));
    });

    test('says plainly when a message cannot go', () async {
      final a = await member('u_alice');
      final t = await direct(a, 'u_bob');
      await expectLater(a.send(t, 'hello'), refusalSaying('Bob Example has not set up secure messages yet'));
      await expectLater(a.send(t, '  \n'), refusalSaying('Write a message'));
      await expectLater(a.send(t, '\u00a0'), refusalSaying('Write a message'));
      await expectLater(a.send(t, 'é' * 60000), refusal('too_long'));
      expect(await texts(a, t), isEmpty);
    });

    test('the size on the wire says only the size class', () async {
      final a = await member('u_alice');
      await member('u_bob');
      final t = await direct(a, 'u_bob');
      for (final n in [1, 2, 50, 100]) {
        await a.send(t, 'x' * n);
      }
      expect({for (final m in s.mail) '${obj(m['msg'])['ciphertext']}'.length}, hasLength(1));
    });

    test('after a lost answer the very same message goes again, and arrives once', () async {
      final a = await member('u_alice'), b = await member('u_bob');
      final t = await direct(a, 'u_bob');
      s.after = (_, path) {
        if (path == '/messages') throw http.ClientException('lost');
      };
      final m = await a.send(t, 'only once');
      expect(m.status, 'failed');
      expect(m.error, contains('connection'));
      s.after = null;
      final kept = (await a.messages(t)).items.single;
      expect((await a.retry(kept)).id, m.id);
      expect((await a.messages(t)).items.single.status, 'sent');
      expect((await b.sync()).received, 1);
      expect(await texts(b, 'd:u_alice'), ['only once']);
    });

    test('half a surrogate pair is replaced, not sent broken', () async {
      final a = await member('u_alice'), b = await member('u_bob');
      await a.send(await direct(a, 'u_bob'), 'ok ${String.fromCharCode(0xD83E)}!');
      await b.sync();
      expect(await texts(b, 'd:u_alice'), ['ok \uFFFD!']);
    });
  });

  group('keys are pinned on first use', () {
    test('a swapped key gets nothing and blocks sending, verified or not', () async {
      for (final verified in [false, true]) {
        s = FakeSecureServer();
        final a = await member('u_alice'), evil = await member('u_mallory');
        await member('u_bob');
        final t = await direct(a, 'u_bob');
        await a.send(t, 'before');
        if (verified) await a.verify('u_bob', trustedOf(a, 'u_bob'));
        swapKey('u_bob', evil);
        await expectLater(a.send(t, 'secret'), refusal('keys_changed'));
        expect(s.mail, hasLength(1));
        final c = a.contact('u_bob');
        expect((c.status, c.wasVerified), (ContactStatus.changed, verified));
        expect(await texts(a, t), ['before']);
        if (verified) {
          await expectLater(a.accept('u_bob', freshOf(a, 'u_bob'), compared: false), refusal('keys_changed'));
        }
        await expectLater(a.accept('u_bob', ['SOMETHING ELSE'], compared: true), refusal('keys_changed'));
        expect(a.contact('u_bob').status, ContactStatus.changed);
      }
    });

    test('mail signed by a swapped key is kept aside unopened, never shown under the contact', () async {
      final a = await member('u_alice'), b = await member('u_bob'), evil = await member('u_mallory');
      await b.send(await direct(b, 'u_alice'), 'really bob');
      await a.sync();
      await evil.send(await direct(evil, 'u_alice'), 'forged from bob');
      swapKey('u_bob', evil);
      (s.mail.single['msg']! as Json)..['sender_user_id'] = 'u_bob'..['sender_device_id'] = deviceOf('u_bob')['device_id'];
      final r = await a.sync();
      expect((r.received, r.held), (0, 1));
      expect((await a.held()).single.reason, 'new_key');
      // Even if the member accepts that key, words signed as someone else do not turn into Bob's.
      expect(await a.accept('u_bob', freshOf(a, 'u_bob'), compared: false), (received: 0, rejected: 1));
      expect(await texts(a, 'd:u_bob'), ['really bob']);
    });

    test("a contact's new device: held, accepted, then readable; refusing keeps the old devices working", () async {
      final a = await member('u_alice'), b = await member('u_bob');
      final t = await direct(a, 'u_bob');
      await a.send(t, 'one');
      await b.sync();
      final b2 = await member('u_bob');
      expect(b2.state.deviceState, 'pending');
      await b.approve((await b.myDevices()).firstWhere((d) => d.trust == DeviceTrust.pending).device);
      await b2.myDevices();
      await b2.send(await direct(b2, 'u_alice'), 'from my tablet');
      expect((await a.sync()).held, 1);
      final c = a.contact('u_bob');
      expect(c.status, ContactStatus.changed);
      expect([for (final p in c.fresh) p.endorsed], [true]); // Bob's first device signed for it, and that was checked here
      await expectLater(a.send(t, 'two'), refusalSaying('new or changed keys'));
      await a.refuse('u_bob', freshOf(a, 'u_bob'));
      expect(a.contact('u_bob').status, ContactStatus.unverified);
      s.mail.clear();
      await a.send(t, 'only to the first device');
      expect([for (final d in s.mail) d['device_id']], [b.state.deviceId]);
      await a.reconsiderRefused('u_bob');
      expect(await a.accept('u_bob', freshOf(a, 'u_bob'), compared: false), (received: 1, rejected: 0));
      expect(await texts(a, t), contains('from my tablet'));
      s.mail.clear();
      await a.send(t, 'to both');
      expect({for (final d in s.mail) d['device_id']}, {b.state.deviceId, b2.state.deviceId});
    });

    test('someone verified needs a new comparison; the number already covers the new device', () async {
      final a = await member('u_alice'), b = await member('u_bob');
      await a.check(['u_bob']);
      await a.verify('u_bob', trustedOf(a, 'u_bob'));
      await member('u_bob');
      await b.approve((await b.myDevices()).firstWhere((d) => d.trust == DeviceTrust.pending).device);
      await a.check(['u_bob']);
      await expectLater(a.accept('u_bob', freshOf(a, 'u_bob'), compared: false), refusalSaying('comparing'));
      await b.check(['u_alice']);
      expect(a.contact('u_bob').safetyNumber, b.contact('u_alice').safetyNumber);
      await a.accept('u_bob', freshOf(a, 'u_bob'), compared: true);
      expect(a.contact('u_bob').status, ContactStatus.verified);
    });

    test('an approval signed for another device, or by a key not pinned, endorses nothing', () async {
      final a = await member('u_alice'), b = await member('u_bob');
      await a.check(['u_bob']);
      await member('u_bob');
      await b.approve((await b.myDevices()).firstWhere((d) => d.trust == DeviceTrust.pending).device);
      final e = s.history['u_bob']!.last;
      e['statement'] = '${e['statement']}'.replaceFirst('u_bob', 'u_eve');
      e['hash'] = sha256Hex(utf8Bytes(canonicalText({...e}..remove('hash'))));
      await a.check(['u_bob']);
      expect([for (final p in a.contact('u_bob').fresh) p.endorsed], [false]);
    });

    test('notices a rewritten history, and a first key the history does not account for', () async {
      final a = await member('u_alice'), evil = await member('u_mallory'), c = await member('u_carol');
      await member('u_bob');
      await a.check(['u_bob']);
      s.history['u_bob']![0]['hash'] = '0' * 64;
      await expectLater(a.send(await direct(a, 'u_bob'), 'x'), refusal('keys_changed'));
      expect(a.contact('u_bob').alarm, 'history');
      s.history['u_bob']![0]['hash'] = sha256Hex(utf8Bytes(canonicalText({...s.history['u_bob']![0]}..remove('hash'))));
      swapKey('u_bob', evil);
      await expectLater(c.send(await direct(c, 'u_bob'), 'x'), refusal('keys_changed'));
      expect(s.mail, isEmpty);
    });

    test('starting over with new keys tells contacts, and the old phone learns it was removed', () async {
      final a = await member('u_alice'), b = await member('u_bob');
      final t = await direct(a, 'u_bob');
      await a.send(t, 'one');
      s.waitHours = 0;
      final n = await member('u_bob');
      await n.recover();
      await n.finishRecovery();
      expect(n.state.deviceState, 'active');
      await expectLater(a.send(t, 'two'), refusal('keys_changed'));
      expect('${(a.contact('u_bob').alarm, a.contact('u_bob').devices)}', '${('reset', <Pin>[])}');
      await expectLater(b.sync(), refusal('device_removed'));
      expect(b.state.deviceState, 'removed');
      await expectLater(b.send(await direct(b, 'u_alice'), 'x'), refusal('device_removed'));
    });

    test('one damaged or ended device never stops the good one', () async {
      final a = await member('u_alice'), b = await member('u_bob');
      final t = await direct(a, 'u_bob');
      await a.send(t, 'one');
      final web = obj(jsonDecode(File('test/agora/fixtures/securemsg_web.json').readAsStringSync()));
      s.devices.addAll([{...deviceOf('u_bob'), 'device_id': 'ended', 'openpgp_key': obj(web['ends'])['key']},
        {...deviceOf('u_bob'), 'device_id': 'junk', 'openpgp_key': '-----BEGIN PGP PUBLIC KEY BLOCK-----\n\njunk\n-----END PGP PUBLIC KEY BLOCK-----'}]);
      await a.send(t, 'two');
      expect([for (final d in s.mail) d['device_id']], [b.state.deviceId, b.state.deviceId]);
    });
  });

  group('what a hostile server or sender cannot do', () {
    test('a message the server relabels as someone else\'s never shows', () async {
      await member('u_alice');
      final b = await member('u_bob'), m = await member('u_mallory');
      await b.check(['u_alice', 'u_mallory']);
      await m.send(await direct(m, 'u_bob'), 'hi from alice, honest');
      (s.mail.single['msg']! as Json)..['sender_user_id'] = 'u_alice'..['sender_device_id'] = deviceOf('u_alice')['device_id'];
      final r = await b.sync();
      expect('${(r.received, r.rejected)}', '${(0, {'u_alice': 1})}');
      expect(b.conversations(), isEmpty);
      expect(s.mail, isEmpty);
    });

    test('the same message never shows twice, whatever ids it is given, also after it was deleted', () async {
      final a = await member('u_alice'), b = await member('u_bob');
      await a.send(await direct(a, 'u_bob'), 'approve transfer');
      final saved = copyOf(s.mail.single);
      await b.sync();
      for (final change in [{'msg': 'fresh-id-1'}, <String, Object?>{}, {'conv': 'other-conversation'}, {'msg': 'fresh-id-2', 'conv': 'third-conversation'}]) {
        final d = copyOf(saved);
        obj(obj(d['msg'])['header']).addAll(change);
        s.mail.add(d);
        await b.sync();
        expect(s.mail, isEmpty);
      }
      expect(await texts(b, 'd:u_alice'), ['approve transfer']);
      await b.clear('d:u_alice');
      s.mail.addAll([copyOf(saved), copyOf(saved)]);
      expect((await b.sync()).received, 0);
      expect(b.conversations(), isEmpty);
    });

    test("someone else's words cannot be passed off as one's own", () async {
      final a = await member('u_alice'), b = await member('u_bob'), m = await member('u_mallory');
      await a.send(await direct(a, 'u_bob'), 'my unpublished idea');
      final item = copyOf(s.mail.single);
      await b.sync();
      // Even if the directory listed Alice's public key as Mallory's.
      deviceOf('u_mallory')['openpgp_key'] = a.state.publicKey;
      (item['msg']! as Json)..['sender_user_id'] = 'u_mallory'..['sender_device_id'] = m.state.deviceId
        ..['header'] = {'v': 2, 'suite': 'openpgp', 'conv': 'mallory-conv', 'msg': 'mallory-msg'};
      s.mail.add(item);
      expect((await b.sync()).received, 0);
      expect([for (final c in b.conversations()) c.thread], ['d:u_alice']);
      expect(await texts(b, 'd:u_alice'), ['my unpublished idea']);
    });

    test('signed text that is not exactly an Agora message is never shown, and a bad date breaks nothing', () async {
      final a = await member('u_alice'), b = await member('u_bob'), m = await member('u_mallory');
      const day = 86400000;
      final now = DateTime.now().millisecondsSinceEpoch;
      await a.send(await direct(a, 'u_bob'), 'fine');
      await sendRaw(s, a, [b], raw: utf8Bytes('I quit.'));
      await sendRaw(s, a, [b], raw: padBytes(utf8Bytes('I quit.')));
      await sendRaw(s, a, [b], sent: now + day);
      await sendRaw(s, a, [b], sent: now - 40 * day);
      await sendRaw(s, a, [b], sent: -1);
      // Lists other people without being a group message; or is not for this device at all.
      await sendRaw(s, a, [b], listed: [partyOf(b), partyOf(m)]..sort((x, y) => x.device.compareTo(y.device)));
      await sendRaw(s, a, [b], listed: [partyOf(m)]);
      final r = await b.sync();
      expect('${(r.received, r.rejected)}', '${(1, {'u_alice': 7})}');
      expect(await texts(b, 'd:u_alice'), ['fine']);
      expect(s.mail, isEmpty);
    });

    test('a third person cannot write into a conversation of two', () async {
      final a = await member('u_alice'), b = await member('u_bob'), m = await member('u_mallory');
      final t = await direct(a, 'u_bob');
      await a.send(t, 'hi bob');
      await b.sync();
      await b.check(['u_mallory']);
      await sendRaw(s, m, [b], conv: a.conversation(t)!.conv, body: 'injected');
      expect((await b.sync()).rejected, {'u_mallory': 1});
      expect(await texts(b, 'd:u_alice'), ['hi bob']);
    });

    test('mailbox entries that make no sense are dropped without stopping the rest', () async {
      final a = await member('u_alice'), b = await member('u_bob');
      await a.send(await direct(a, 'u_bob'), 'fine');
      final good = s.mail.single;
      s.mail = [{...copyOf(good), 'delivery_id': 'x1', 'msg': {...obj(good['msg']), 'header': null}},
        {...copyOf(good), 'delivery_id': 'x2', 'msg': {...obj(good['msg']), 'header': {'v': 2, 'suite': 'openpgp', 'conv': 'other-conv', 'msg': 'other-msg'}, 'sender_device_id': 'nobody'}},
        good];
      expect((await b.sync()).received, 1);
      expect(s.mail, isEmpty);
    });
  });

  group('my own devices', () {
    test('a device added to my account gets no copies until I approve it here', () async {
      final a = await member('u_alice'), evil = await member('u_mallory');
      await member('u_bob');
      s.devices.add({...deviceOf('u_mallory'), 'device_id': 'ghost', 'user_id': 'u_alice'});
      await a.send(await direct(a, 'u_bob'), 'secret');
      expect([for (final d in s.mail) d['device_id']], isNot(contains('ghost')));
      final row = (await a.myDevices()).firstWhere((d) => d.device.deviceId == 'ghost');
      expect(row.trust, DeviceTrust.fresh);
      expect(SecureDevice.fingerprintShown(row.device), evil.state.fpr);
      expect(a.contact('u_bob').status, ContactStatus.unverified); // my own list does not block writing to others
    });

    test('an approved second device gets copies, and asks me about the first', () async {
      final a = await member('u_alice');
      await member('u_bob');
      final a2 = await member('u_alice');
      await expectLater(a2.sync(), refusal('device_pending'));
      await a.approve((await a.myDevices()).firstWhere((d) => d.trust == DeviceTrust.pending).device);
      final t = await direct(a, 'u_bob');
      await a.send(t, 'seen on both');
      expect({for (final d in await a2.myDevices()) d.trust}, {DeviceTrust.fresh, DeviceTrust.thisOne});
      expect((await a2.sync()).held, 1);
      await a2.acceptOwnDevice(a.state.fpr);
      final got = (await a2.messages('d:u_bob')).items.single;
      expect((got.body, got.outgoing), ('seen on both', true));
      await a.revoke(a2.state.deviceId);
      s.mail.clear();
      await a.send(t, 'x');
      expect([for (final d in s.mail) d['user_id']], ['u_bob']);
      expect(stateOf(a, 'u_alice', a2.state.fpr), PinState.retired);
    });

    test('approving signs for the key that was on the screen, whatever Agora writes next to it', () async {
      final a = await member('u_alice');
      final a2 = await member('u_alice');
      final row = (await a.myDevices()).firstWhere((d) => d.trust == DeviceTrust.pending);
      s.devices.last['fingerprint'] = 'F' * 64;
      await expectLater(a.approve(row.device), throwsA(isA<SecureError>()));
      expect(freshOf(a, 'u_alice') + trustedOf(a, 'u_alice'), isNot(contains(a2.state.fpr)));
    });
  });

  group('nothing is lost when things change underway', () {
    test('mail from a device its owner removed before I looked is still shown', () async {
      final a = await member('u_alice'), b = await member('u_bob');
      final t = await direct(a, 'u_bob');
      await a.send(t, 'first');
      await b.sync();
      await a.send(t, 'second');
      await a.revoke(a.state.deviceId);
      final r = await b.sync();
      expect('${(r.received, r.held, r.rejected)}', '${(1, 0, <String, int>{})}');
      expect(await texts(b, 'd:u_alice'), ['first', 'second']);
    });

    test('mail from someone I can no longer look up is kept aside, not destroyed', () async {
      final a = await member('u_alice'), b = await member('u_bob');
      await a.send(await direct(a, 'u_bob'), 'hello from before');
      s.disconnect('u_alice', 'u_bob');
      expect((await b.sync()).held, 1);
      final h = (await b.held()).single;
      expect((h.reason, h.fromUser, h.fpr), ('unknown_sender', 'u_alice', a.state.fpr));
      expect((await b.trustHeldSender('u_alice', a.state.fpr)).received, 1);
      expect(await texts(b, 'd:u_alice'), ['hello from before']);
      expect(await b.held(), isEmpty);
    });

    test('discarding what was kept aside does not bring it back', () async {
      final a = await member('u_alice'), b = await member('u_bob');
      await a.send(await direct(a, 'u_bob'), 'x');
      final saved = copyOf(s.mail.single);
      s.disconnect('u_alice', 'u_bob');
      await b.sync();
      await b.discardHeld('u_alice');
      s.mail.add(saved);
      final r = await b.sync();
      expect((r.received, r.held), (0, 0));
    });

    test('nothing is acknowledged when the network fails halfway', () async {
      final a = await member('u_alice'), b = await member('u_bob');
      await a.send(await direct(a, 'u_bob'), 'keep me');
      s.before = (u, path) => u == 'u_bob' && path == '/bundles/query' ? throw const SocketException('down') : null;
      await expectLater(b.sync(), refusal('offline'));
      expect(s.mail, hasLength(1));
      s.before = null;
      expect((await b.sync()).received, 1);
    });

    test('nothing is acknowledged when the phone cannot store it, and it arrives once there is room', () async {
      final a = await member('u_alice');
      final pb = phone('u_bob');
      final b = await pb.setUp();
      await a.send(await direct(a, 'u_bob'), 'wait for me');
      await b.check(['u_alice']);
      final other = sqlite3.open(pb.dir.listSync().whereType<File>().single.path);
      other.execute("CREATE TRIGGER full BEFORE INSERT ON msgs BEGIN SELECT RAISE(ABORT, 'no room'); END");
      await expectLater(b.sync(), refusal('storage_blocked'));
      expect(s.mail, hasLength(1));
      expect(b.conversations(), isEmpty);
      other.execute('DROP TRIGGER full');
      other.close();
      expect((await b.sync()).received, 1);
      expect(await texts(b, 'd:u_alice'), ['wait for me']);
    });
  });

  group('small groups', () {
    Future<({SecureDevice a, SecureDevice b, SecureDevice c, String t})> setUpGroup({bool join = true}) async {
      final a = await member('u_alice'), b = await member('u_bob'), c = await member('u_carol');
      final t = (await a.startGroup(['u_bob', 'u_carol'], 'Protein folding')).thread;
      if (join) {
        for (final d in [b, c]) {
          await d.joinGroup((await d.invitations()).single);
        }
      }
      return (a: a, b: b, c: c, t: t);
    }

    test('everyone who joined reads and answers; the name travels inside the message only', () async {
      final (:a, :b, :c, :t) = await setUpGroup();
      await a.send(t, 'welcome');
      expect(jsonEncode([s.groups, s.mail]), isNot(contains('Protein')));
      for (final d in [b, c]) {
        expect((await d.sync()).received, 1);
        expect(d.title(d.conversation(t)!), 'Protein folding');
      }
      await b.send(t, 'thanks');
      await c.sync();
      expect(await texts(c, t), ['welcome', 'thanks']);
    });

    test('someone who has not joined gets nothing and is named', () async {
      final (:a, :b, c: _, :t) = await setUpGroup(join: false);
      await expectLater(a.send(t, 'early'), refusalSaying('Nobody else has joined'));
      await b.joinGroup((await b.invitations()).single);
      final m = await a.send(t, 'hello');
      expect('${(m.status, m.missed)}', '${('sent', ['u_carol'])}');
      expect([for (final d in s.mail) d['user_id']], ['u_bob']);
    });

    test('a person the server adds gets nothing until I accept them; their mail waits too', () async {
      final (:a, b: _, c: _, :t) = await setUpGroup();
      final m = await member('u_mallory');
      (s.groups.single['members']! as Json)['u_mallory'] = 'joined';
      await expectLater(a.send(t, 'private'), refusal('group_changed'));
      expect(s.mail, isEmpty);
      expect(a.conversation(t)!.joining, ['u_mallory']);
      await m.sync();
      await m.acceptMembers(t, m.conversation(t)!.joining);
      await m.send(t, 'hi all');
      expect((await a.sync()).held, 1);
      await a.acceptMembers(t, ['u_mallory']);
      expect(await texts(a, t), ['hi all']);
      await a.send(t, 'now you too');
      expect([for (final d in s.mail) if (d['user_id'] == 'u_mallory') d], hasLength(1));
    });

    test('people who leave get nothing more, and I cannot write after leaving', () async {
      final (:a, b: _, :c, :t) = await setUpGroup();
      await c.leaveGroup(t);
      await a.send(t, 'still here?');
      expect([for (final d in s.mail) d['user_id']], ['u_bob']);
      await expectLater(c.send(t, 'one more'), refusalSaying('not in this group'));
    });

    test("one member's changed key blocks the group; without a device only on request", () async {
      final (:a, :b, c: _, :t) = await setUpGroup();
      await a.send(t, 'one');
      await b.revoke(b.state.deviceId);
      await expectLater(a.send(t, 'two'), throwsA(isA<SecureError>().having((e) => (e.code, e.users.join()), 'who', ('no_devices', 'u_bob'))));
      expect((await a.send(t, 'two', skipMissing: true)).missed, ['u_bob']);
      swapKey('u_carol', await member('u_mallory'));
      await expectLater(a.send(t, 'three', skipMissing: true), refusalSaying('Carol Example has new or changed keys'));
    });

    test('a one-to-one message cannot slip into a group, nor the other way round', () async {
      final (:a, :b, c: _, :t) = await setUpGroup();
      final d = await direct(a, 'u_bob');
      await a.send(d, 'just us');
      await b.sync();
      await sendRaw(s, a, [b], conv: b.conversation(t)!.conv, body: 'not a group message');
      await sendRaw(s, a, [b], conv: a.conversation(d)!.conv, group: (title: '', members: ['u_alice', 'u_bob'], version: 1));
      final r = await b.sync();
      expect('${(r.received, r.rejected)}', '${(0, {'u_alice': 2})}');
      expect(await texts(b, t), isEmpty);
      expect(await texts(b, 'd:u_alice'), ['just us']);
    });

    test('does not open a group with people I did not choose', () async {
      final a = await member('u_alice');
      s.before = (_, path) => path != '/groups' ? null : http.Response(jsonEncode({'conv': 'conv-12345678', 'version': 1, 'my_state': 'joined',
        'owner_user_id': 'u_alice', 'invited_by': null, 'created_at': '', 'members': [for (final u in ['u_alice', 'u_bob', 'u_carol', 'u_mallory'])
          {'user_id': u, 'display_name': u, 'state': 'invited', 'reachable': true}]}), 200);
      await expectLater(a.startGroup(['u_bob', 'u_carol'], 'x'), refusalSaying('did not choose'));
      expect(a.conversations(), isEmpty);
    });
  });

  group('on the phone', () {
    test('nothing readable is in the files; without the keychain entry they cannot be opened', () async {
      final p = phone('u_alice');
      final a = await p.setUp();
      await member('u_bob');
      await a.send(await direct(a, 'u_bob'), 'draft theorem 4');
      final raw = latin1.decode(a.vault.rawFile);
      for (final secret in ['theorem', 'PRIVATE', 'u_bob', 'u_alice', 'Bob', a.state.fpr]) {
        expect(raw, isNot(contains(secret)), reason: secret);
      }
      expect(p.keys.values.keys, [Vault.keyName('u_alice')]);
      p.session.close();
      p.keys.values.clear();
      await expectLater(p.session.open('u_alice'), refusal('damaged'));
      await p.session.erase('u_alice');
      expect(await p.session.open('u_alice'), isNull);
      expect(p.dir.listSync(), isEmpty);
    });

    test('one damaged record does not hide the others, and records cannot change places', () async {
      final p = phone('u_alice');
      final a = await p.setUp();
      await member('u_bob');
      final t = await direct(a, 'u_bob');
      for (final x in ['one', 'two', 'three', 'four']) {
        await a.send(t, x);
      }
      final db = sqlite3.open(p.dir.listSync().whereType<File>().single.path);
      final rows = db.select('SELECT id, box FROM msgs ORDER BY seq');
      db..execute('UPDATE msgs SET box = ? WHERE id = ?', [Uint8List.fromList(rows[1]['box'] as Uint8List)..[20] ^= 1, rows[1]['id']])
        ..execute('UPDATE msgs SET box = ? WHERE id = ?', [rows[3]['box'], rows[2]['id']])..close();
      expect(await texts(a, t), ['one', 'four']);
    });

    test('pages of a long conversation', () async {
      final a = await member('u_alice'), b = await member('u_bob');
      final t = await direct(a, 'u_bob');
      for (var i = 0; i < 70; i++) {
        await a.send(t, '$i ${'A' * (i % 20 == 0 ? 90000 : 5)}');
      }
      expect((await b.sync()).received, 70);
      final last = await b.messages('d:u_alice', limit: 30);
      expect(last.more, isTrue);
      expect([for (final m in last.items) int.parse(m.body.split(' ').first)], [for (var i = 40; i < 70; i++) i]);
      final older = await b.messages('d:u_alice', before: last.items.first.seq);
      expect((older.more, older.items.length), (false, 40));
    });

    test('disappearing messages end on both phones, also while closed, and cannot come back', () async {
      final a = await member('u_alice');
      final pb = phone('u_bob');
      final b = await pb.setUp();
      final t = await direct(a, 'u_bob');
      await a.setTtl(t, 3600);
      await a.send(t, 'self-destructs');
      final saved = copyOf(s.mail.single);
      await b.sync();
      final m = (await b.messages('d:u_alice')).items.single;
      expect(m.expiresAt! - m.sent, 3600000);
      final later = DateTime.now().millisecondsSinceEpoch + 3601000;
      expect(await a.purge(now: later), 1);
      expect(a.conversations().single.preview, isNull);
      pb.session.close();
      expect(Vault.purgeClosed(pb.dir, 'u_bob', later), 1);
      final again = (await pb.session.open('u_bob'))!;
      expect(await texts(again, 'd:u_alice'), isEmpty);
      s.mail.add(saved);
      expect((await again.sync()).received, 0);
    });

    test('when setting up fails halfway, no dead device stays behind', () async {
      final p = phone('u_alice');
      p.dir.deleteSync();
      File(p.dir.path).writeAsStringSync('in the way');
      await expectLater(p.setUp(), refusal('storage_blocked'));
      expect(s.live('u_alice'), isEmpty);
      expect(p.keys.values, isEmpty);
      File(p.dir.path).deleteSync();
    });
  });
}
