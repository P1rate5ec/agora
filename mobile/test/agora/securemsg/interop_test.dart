/// The phone and the web client read each other's keys, messages, proofs and backups. Both directions are recorded
/// files made with throwaway keys; web/src/lib/securemsg/__tests__/phone.test.ts says how to write them again.
library;

import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:zulip/agora/securemsg/openpgp/bytes.dart';
import 'package:zulip/agora/securemsg/openpgp/keys.dart';
import 'package:zulip/agora/securemsg/openpgp/message.dart';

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

  test('writes to every kind of key, alone and together', () async {
    // The web client's side is phone.test.ts; here only that it can be written, and by whom it can be opened.
    final out = await sealTo(_bytes('x'), [for (final k in keys.keys) public(k)], phone);
    expect(utf8.decode(await openFrom(out, public('phone'), phone)), 'x');
    expect(utf8.decode(await openFrom(out, public('phone'), await OwnKey.read(keys['web']!['privateKey'] as String))), 'x');
  });
}
