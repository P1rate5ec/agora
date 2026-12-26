/// The phone and the web client read each other's keys, messages, proofs and backups. Both directions are recorded
/// files made with throwaway keys; web/src/lib/securemsg/__tests__/phone.test.ts says how to write them again.
library;

import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:zulip/agora/api/json_http.dart' show obj;
import 'package:zulip/agora/auth/token_store.dart';
import 'package:zulip/agora/securemsg/backup.dart';
import 'package:zulip/agora/securemsg/base.dart' show SecureError, b64e, randomBytes, randomId;
import 'package:zulip/agora/securemsg/envelope.dart';
import 'package:zulip/agora/securemsg/kdf.dart';
import 'package:zulip/agora/securemsg/models.dart';
import 'package:zulip/agora/securemsg/openpgp/bytes.dart';
import 'package:zulip/agora/securemsg/openpgp/keys.dart';
import 'package:zulip/agora/securemsg/openpgp/message.dart';
import 'package:zulip/agora/securemsg/safety.dart';
import 'package:zulip/agora/securemsg/vault.dart';
import 'package:zulip/agora/securemsg/wire.dart';

Map<String, dynamic> webFixture() =>
  jsonDecode(File('test/agora/fixtures/securemsg_web.json').readAsStringSync()) as Map<String, dynamic>;
Uint8List _bytes(String s) => Uint8List.fromList(utf8.encode(s));

void main() {
  final web = webFixture();
  final keys = (web['keys'] as Map).cast<String, Map<String, dynamic>>();
  String public(String who) => keys[who]!['publicKey'] as String;
  late OwnKey phone;
  setUpAll(() async => phone = await OwnKey.read(keys['phone']!['privateKey'] as String));
  final refused = throwsA(isA<PgpError>());

  group('made by the web client', () {
    test('keys: same fingerprints, usable now', () async {
      expect(phone.fingerprint, keys['phone']!['fpr']);
      for (final MapEntry(:key, :value) in keys.entries) {
        final k = await PgpKey.read(value['publicKey'] as String);
        expect(k.fingerprint, value['fpr'], reason: key);
        expect(fingerprintOf(value['publicKey'] as String), value['fpr']);
        final use = k.useAt(nowSeconds());
        expect(use.expires, isNull, reason: key);
        expect(use.aead, key != 'old4', reason: key);
      }
    });
    for (final m in (web['good'] as List).cast<Map<String, dynamic>>()) {
      test('opens: ${m['name']}', () async {
        final got = await openFrom(m['message'] as String, public(m['from'] as String), phone);
        if (m['size'] case final int n) {
          expect(got, Uint8List(n)..fillRange(0, n, 7));
        } else {
          expect(utf8.decode(got), m['text']);
        }
        await expectLater(openFrom(m['message'] as String, public('mallory'), phone),
          m['from'] == 'mallory' ? completes : refused);
      });
    }
    for (final m in (web['bad'] as List).cast<Map<String, dynamic>>()) {
      test('refuses: ${m['name']}', () async =>
        expectLater(openFrom(m['message'] as String, public(m['from'] as String), phone),
          throwsA(isA<PgpError>().having((e) => e.message, 'why', m['why']))));
    }
    test('proofs by every kind of key', () async {
      for (final p in (web['proofs'] as List).cast<Map<String, dynamic>>()) {
        final said = _bytes(p['statement'] as String);
        expect(await checkStatement(said, p['signature'] as String, public(p['from'] as String)), isTrue, reason: '${p['from']}');
        expect(await checkStatement([...said, 32], p['signature'] as String, public(p['from'] as String)), isFalse);
        expect(await checkStatement(said, p['signature'] as String, public(p['from'] == 'web' ? 'phone' : 'web')), isFalse);
      }
    });
    for (final k in (web['unusable'] as List).cast<Map<String, dynamic>>()) {
      test('does not write to a key that is: ${k['name']}', () async =>
        expectLater(sealTo(_bytes('x'), [k['key'] as String], phone), refused));
    }
    test('a key with an end date works until then', () async {
      final key = (web['ends'] as Map)['key'] as String, at = (web['ends'] as Map)['at'] as int;
      final k = await PgpKey.read(key);
      expect(k.useAt(at - 1).expires, at);
      expect(() => k.useAt(at), refused);
    });
    test('a key brought from another program is not taken as the phone\'s own', () async {
      for (final who in ['ecc4', 'rsa', 'curve4', 'p256']) {
        await expectLater(OwnKey.read(keys[who]!['privateKey'] as String), refused);
      }
      await expectLater(OwnKey.read(public('web')), refused);
    });
  });

  group('the web client and the phone agree on', () {
    test('safety numbers', () {
      final w = obj(web['safety']);
      final fa = (w['fa']! as List).cast<String>(), fb = (w['fb']! as List).cast<String>();
      expect(safetyNumber('${w['a']}', fa, '${w['b']}', fb), w['number']);
      expect(safetyNumber('${w['b']}', fb, '${w['a']}', fa.reversed.toList()), w['number']);
    });
    test('the key made from a passphrase, at full strength, however accents are typed', () async {
      final k = obj(web['kdf']);
      final params = {'name': 'argon2id', 'm': k['m'], 't': k['t'], 'p': k['p'], 'salt': k['salt']};
      expect((k['m'], k['t'], k['p']), (kdfCost.m, kdfCost.t, kdfCost.p));
      expect(hexOf(await passphraseKey('${k['passphrase']}', params)), k['key']);
      expect(hexOf(await passphraseKey('${k['decomposed']}', params)), k['key']);
    });
    test('a whole message as it lies in the mailbox', () async {
      final m = obj(web['mail']), me = obj(m['me']), item = obj(m['item']);
      final k = await OwnKey.read('${m['my_key']}');
      final s = VaultState(userId: '${me['user']}', deviceId: '${me['device']}', deviceState: 'active', created: 0, privateKey: k.privateArmored,
        publicKey: k.publicArmored, fpr: k.fingerprint, namesKey: b64e(randomBytes(32)));
      final pin = Pin(fpr: fingerprintOf('${m['sender_key']}'), deviceId: '', openpgpKey: '${m['sender_key']}', firstSeen: 0, state: PinState.trusted);
      final sent = (await openItem(s, k, item, pin, 0)).$1.sent;
      final (env, refusal) = await openItem(s, k, item, pin, sent + 1000);
      expect((env.body, refusal), (m['body'], null));
      expect((await openItem(s, k, item, pin, sent + maxAge + 1)).$2, 'time');
    });
    test('backup files made on the web', () async {
      final b = obj(web['backup']);
      final d = await openBackup('${b['file']}', '${b['passphrase']}', '${b['user']}');
      expect(d.state.fpr, b['fpr']);
      expect([for (final m in d.messages) m.body], ['history', 'an answer']); // disappearing messages are not in backups
      final bob = d.state.contacts['u_bob']!;
      expect((bob.name, bob.verified!.fprs.single, bob.pins.single.state), ('Bob Example', b['bob'], PinState.trusted));
      expect(safetyNumber('u_alice', [d.state.fpr], 'u_bob', ['${b['bob']}']), b['number']);
      expect(d.seen, hasLength(3)); // also the one that disappears
      Matcher says(String t) => throwsA(isA<SecureError>().having((e) => e.message, 'message', contains(t)));
      await expectLater(openBackup('${b['file']}', 'not that passphrase', '${b['user']}'), says("not this backup's passphrase"));
      await expectLater(openBackup('${b['file']}', '${b['passphrase']}', 'u_bob'), says('another Agora account'));
      await expectLater(openBackup('{}', 'x', 'u_alice'), says('not an Agora'));
      final heavy = obj(jsonDecode('${b['file']}'));
      obj(heavy['kdf'])['m'] = 8000000;
      await expectLater(openBackup(jsonEncode(heavy), '${b['passphrase']}', '${b['user']}'), says('not an Agora'));
    });
  });

  test('writes to every kind of key, alone and together', () async {
    // The web client's side is phone.test.ts; here only that it can be written, and by whom it can be opened.
    final out = await sealTo(_bytes('x'), [for (final k in keys.keys) public(k)], phone);
    expect(utf8.decode(await openFrom(out, public('phone'), phone)), 'x');
    expect(utf8.decode(await openFrom(out, public('phone'), await OwnKey.read(keys['web']!['privateKey'] as String))), 'x');
  });

  test('writes the file the web client\'s test opens', () async {
    final k = await OwnKey.generate();
    const text = 'Lab notebook, page 15: \u00e9\u4e2d\u{1F9EA}';
    final others = [for (final who in keys.keys) if (who != 'phone') who];
    final large = Platform.environment['LARGE'] == null ? 16384 : 262144;
    final env = Envelope.build(conv: randomId(), msg: randomId(), from: (user: 'u_alice', device: 'dev_phone', fpr: k.fingerprint),
      to: [(user: 'u_bob', device: 'dev_web', fpr: keys['web']!['fpr'] as String)], sent: DateTime.now().millisecondsSinceEpoch, expiresAt: null,
      group: null, body: 'from the phone \u00e9');
    final dir = Directory.systemTemp.createTempSync('agora-securemsg-interop');
    final vault = await Vault.create(dir, MemoryTokenStore(), VaultState(userId: 'u_alice', deviceId: 'dev_phone', deviceState: 'active', created: 1,
      privateKey: k.privateArmored, publicKey: k.publicArmored, fpr: k.fingerprint, namesKey: b64e(randomBytes(32))));
    StoredMessage note(String body, {int? ends}) => StoredMessage(id: randomId(), thread: 'd:u_bob', fromUser: 'u_alice', body: body, sent: 1, received: 1,
      outgoing: true, status: 'sent', expiresAt: ends);
    await vault.commit((s) {
      s.contact('u_bob').name = 'Bob Example';
      s.conversations['d:u_bob'] = Conversation(thread: 'd:u_bob', conv: randomId(), group: false, members: ['u_bob']);
      return Changes(put: [note('kept'), note('gone', ends: 1 << 50), note('kept too')], seen: {'k': 1});
    });
    final file = {
      'about': 'Made by mobile/test/agora/securemsg/interop_test.dart. Throwaway keys, used only by tests.',
      'key': {'publicKey': k.publicArmored, 'privateKey': k.privateArmored, 'fpr': k.fingerprint}, 'text': text, 'large_byte': 9,
      'messages': [
        for (final who in others) {'name': 'to $who', 'to': [who], 'message': await sealTo(_bytes(text), [public(who)], k)},
        {'name': 'to everyone', 'to': others, 'message': await sealTo(_bytes(text), [for (final w in others) public(w)], k)},
        {'name': 'to those with AEAD', 'to': ['web', 'rsa', 'p256'], 'message': await sealTo(_bytes(text), [for (final w in ['web', 'rsa', 'p256']) public(w)], k)},
        {'name': 'large', 'to': ['web'], 'size': large, 'message': await sealTo(Uint8List(large)..fillRange(0, large, 9), [public('web')], k)},
      ],
      'statement': 'agora-securemsg/register/v1|u_alice|\u00e9', 'proof': await signStatement(utf8.encode('agora-securemsg/register/v1|u_alice|\u00e9'), k),
      'envelope': {'to': 'web', 'user': 'u_alice', 'body': env.body, 'message': await sealTo(env.encode(), [public('web')], k)},
      'backup': {'user': 'u_alice', 'passphrase': 'correct horse battery staple', 'bodies': ['kept', 'kept too'],
        'file': await makeBackup(vault, 'correct horse battery staple', cost: (m: 32, t: 1, p: 1))},
    };
    vault.close();
    dir.deleteSync(recursive: true);
    if (Platform.environment['AGORA_WRITE_WEB_FIXTURE'] case final String to) {
      File(to == '1' ? 'test/agora/fixtures/securemsg_phone.json' : to)
        .writeAsStringSync('${const JsonEncoder.withIndent(' ').convert(file)}\n');
    }
  });
}
