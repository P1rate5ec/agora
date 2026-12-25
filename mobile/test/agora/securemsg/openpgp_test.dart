/// The two AES modes the phone composes over Pointy Castle's AES, against published vectors and OpenSSL, and the
/// strict readers against damaged data.
library;

import 'dart:convert';
import 'dart:math';
import 'dart:typed_data';

import 'package:crypto/crypto.dart' show sha256;
import 'package:flutter_test/flutter_test.dart';
import 'package:zulip/agora/securemsg/openpgp/bytes.dart';
import 'package:zulip/agora/securemsg/openpgp/key_wrap.dart';
import 'package:zulip/agora/securemsg/openpgp/keys.dart';
import 'package:zulip/agora/securemsg/openpgp/message.dart';
import 'package:zulip/agora/securemsg/openpgp/ocb.dart';
import 'package:zulip/agora/securemsg/openpgp/packets.dart';

Uint8List _upTo(int n) => Uint8List.fromList(List.generate(n, (i) => i));
final _none = Uint8List(0);

void main() {
  group('AES-OCB', () {
    test('RFC 7253 appendix A', () {
      final ocb = AesOcb(_upTo(16));
      Uint8List nonce(int last) => unhex('BBAA998877665544332211${hexOf([last])}');
      expect(hexOf(ocb.encrypt(_none, nonce(0), _none)), '785407bfffc8ad9edcc5520ac9111ee6');
      expect(hexOf(ocb.encrypt(_upTo(8), nonce(1), _upTo(8))), '6820b3657b6f615a5725bda0d3b4eb3a257c9af1f8f03009');
      expect(hexOf(ocb.encrypt(_none, nonce(2), _upTo(8))), '81017f8203f081277152fade694a0a00');
      expect(hexOf(ocb.encrypt(_upTo(8), nonce(3), _none)), '45dd69f8f5aae72414054cd1f35d82760b2cd00d2f99bfa9');
      expect(hexOf(ocb.encrypt(_upTo(16), nonce(4), _upTo(16))),
        '571d535b60b277188be5147170a9a22c3ad7a4ff3835b8c5701c1ccec8fc3358');
    });
    test('RFC 7253 iterated test, all key sizes', () {
      for (final (size, want) in [(16, '67e944d23256c5e0b6c61fa22fdf1ea2'), (24, 'f673f2c3e7174aae7bae986ca9f29e17'),
          (32, 'd90eb8e9c977c88b79dd793d7ffa161c')]) {
        final ocb = AesOcb(Uint8List(size)..last = 128);
        final c = BytesBuilder();
        for (var i = 0; i < 128; i++) {
          final s = Uint8List(i);
          c..add(ocb.encrypt(s, be(3 * i + 1, 12), s))
            ..add(ocb.encrypt(s, be(3 * i + 2, 12), _none))
            ..add(ocb.encrypt(_none, be(3 * i + 3, 12), s));
        }
        expect(hexOf(ocb.encrypt(_none, be(385, 12), c.toBytes())), want);
      }
    });
    test('300 inputs give the same bytes as OpenSSL', () {
      // The digest over OpenSSL's outputs for the same derived inputs (Python cryptography AESOCB3).
      Uint8List derived(String tag, int n) {
        final out = BytesBuilder();
        for (var i = 0; out.length < n; i++) {
          out.add(sha256.convert(utf8.encode('$tag$i')).bytes);
        }
        return Uint8List.sublistView(out.toBytes(), 0, n);
      }
      final all = BytesBuilder();
      for (var i = 0; i < 300; i++) {
        final ocb = AesOcb(derived('k$i', const [16, 24, 32][i % 3]));
        final n = derived('n$i', 12 + i % 4), p = derived('p$i', i * 7 % 500), a = derived('a$i', i % 40);
        final c = ocb.encrypt(p, n, a);
        expect(ocb.decrypt(c, n, a), p);
        all.add(c);
      }
      expect(sha256.convert(all.toBytes()).toString(), '01c1575b4b54858a2eaaded96774395c6b9588d02fb34cfea8889a2264233e0e');
    });
    test('any changed bit is refused', () {
      final ocb = AesOcb(randomBytes(32));
      final n = randomBytes(15), a = randomBytes(20), p = randomBytes(37);
      final c = ocb.encrypt(p, n, a);
      for (var i = 0; i < c.length * 8; i++) {
        final x = Uint8List.fromList(c)..[i ~/ 8] ^= 1 << (i % 8);
        expect(() => ocb.decrypt(x, n, a), throwsA(isA<PgpError>()));
      }
      expect(() => ocb.decrypt(c, n, Uint8List.fromList(a)..[3] ^= 1), throwsA(isA<PgpError>()));
      expect(() => ocb.decrypt(c, Uint8List.fromList(n)..[3] ^= 1, a), throwsA(isA<PgpError>()));
      expect(() => ocb.decrypt(Uint8List.sublistView(c, 0, 15), n, a), throwsA(isA<PgpError>()));
    });
  });

  test('AES key wrap: RFC 3394 vectors, and a changed bit is refused', () {
    expect(hexOf(aesWrap(_upTo(16), unhex('00112233445566778899AABBCCDDEEFF'))), '1fa68b0a8112b447aef34bd8fb5a7b829d3e862371d2cfe5');
    final data = unhex('00112233445566778899AABBCCDDEEFF000102030405060708090A0B0C0D0E0F');
    final wrapped = aesWrap(_upTo(32), data);
    expect(hexOf(wrapped), '28c9f404c4b810f4cbccb35cfb87f8263f5786e2d80ed326cbc7f0e71a99f43bfb988b9b7a02dd21');
    expect(aesUnwrap(_upTo(32), wrapped), data);
    for (var i = 0; i < wrapped.length; i++) {
      expect(() => aesUnwrap(_upTo(32), Uint8List.fromList(wrapped)..[i] ^= 4), throwsA(isA<PgpError>()));
    }
  });

  group('damaged data', () {
    late OwnKey a, b;
    late String message;
    setUpAll(() async {
      a = await OwnKey.generate();
      b = await OwnKey.generate();
      message = await sealTo(_upTo(200), [b.publicArmored], a);
    });
    final refused = throwsA(isA<PgpError>());

    test('round trip, and the key survives being written down', () async {
      expect(await openFrom(message, a.publicArmored, b), _upTo(200));
      final again = await OwnKey.read(b.privateArmored);
      expect(again.fingerprint, b.fingerprint);
      expect(await openFrom(message, a.publicArmored, again), _upTo(200));
      await expectLater(openFrom(message, b.publicArmored, b), refused);
      await expectLater(openFrom(message, a.publicArmored, a), refused);
    });
    test('no single changed byte of a message is accepted', () async {
      final raw = dearmor(message, 'MESSAGE');
      for (var i = 0; i < raw.length; i++) {
        final x = Uint8List.fromList(raw)..[i] ^= 1 << (i % 8);
        await expectLater(openFrom(armor('MESSAGE', x), a.publicArmored, b), refused, reason: 'byte $i');
      }
      for (final n in [1, 50, raw.length ~/ 2, raw.length - 1]) {
        await expectLater(openFrom(armor('MESSAGE', raw.sublist(0, n)), a.publicArmored, b), refused);
      }
      await expectLater(openFrom(armor('MESSAGE', [...raw, 0]), a.publicArmored, b), refused);
      await expectLater(openFrom(armor('MESSAGE', [...raw, ...raw]), a.publicArmored, b), refused);
    });
    test('no single changed byte of a public key is accepted as the same key', () async {
      final raw = dearmor(a.publicArmored, 'PUBLIC KEY BLOCK');
      for (var i = 0; i < raw.length; i++) {
        final x = armor('PUBLIC KEY BLOCK', Uint8List.fromList(raw)..[i] ^= 1 << (i % 8));
        var ok = false;
        try {
          final k = await PgpKey.read(x);
          k.useAt(nowSeconds());
          ok = true;
        } on PgpError { /* expected */ }
        expect(ok, isFalse, reason: 'byte $i');
      }
    });
    test('noise never gets past the readers, and never crashes them', () async {
      final random = Random(7);
      for (var i = 0; i < 3000; i++) {
        final x = Uint8List.fromList(List.generate(random.nextInt(300), (_) => random.nextInt(256)));
        if (x.isNotEmpty && i.isOdd) x[0] = 0xC0 | [1, 2, 6, 14, 18][i % 5];
        for (final f in <Object? Function()>[() => readPackets(x), () => PublicPart.parse(x), () => SignaturePart.parse(x)]) {
          try {
            f();
          } on PgpError { /* expected */ }
        }
        for (final kind in ['MESSAGE', 'PUBLIC KEY BLOCK']) {
          final t = x.isEmpty ? '' : armor(kind, x);
          await expectLater(kind == 'MESSAGE' ? openFrom(t, a.publicArmored, b) : PgpKey.read(t), refused);
        }
      }
    });
    test('armor: one spelling only', () {
      final raw = _upTo(100);
      final good = armor('SIGNATURE', raw);
      expect(dearmor(good, 'SIGNATURE'), raw);
      for (final x in [good.replaceFirst('\n\n', '\nVersion: 1\n\n'), 'hello\n$good', '$good$good', good.replaceAll('SIGNATURE', 'MESSAGE'),
          good.replaceFirst('AA', 'A='), good.replaceFirst('AA', '*A'), good.replaceFirst('-----END', '=AAAA\n-----END'), '', '-----BEGIN PGP SIGNATURE-----']) {
        expect(() => dearmor(x, 'SIGNATURE'), refused, reason: x);
      }
    });
    test('proofs: only the exact words, only by that key', () async {
      final proof = await signStatement(utf8.encode('agora|x'), a);
      expect(await checkStatement(utf8.encode('agora|x'), proof, a.publicArmored), isTrue);
      expect(await checkStatement(utf8.encode('agora|y'), proof, a.publicArmored), isFalse);
      expect(await checkStatement(utf8.encode('agora|x'), proof, b.publicArmored), isFalse);
      expect(await checkStatement(utf8.encode('agora|x'), 'junk', a.publicArmored), isFalse);
      // A signature made on a clock far ahead is not believed yet; five minutes is fine.
      final now = DateTime.now().millisecondsSinceEpoch;
      final early = await signStatement(utf8.encode('x'), a, now: now + 200000);
      expect(await checkStatement(utf8.encode('x'), early, a.publicArmored), isTrue);
      final tooEarly = await signStatement(utf8.encode('x'), a, now: now + 400000);
      expect(await checkStatement(utf8.encode('x'), tooEarly, a.publicArmored), isFalse);
    });
    test('a key made on a clock a little ahead can be written to, and used, at once', () async {
      final now = DateTime.now().millisecondsSinceEpoch;
      final ahead = await OwnKey.generate(now: now + 120000);
      expect(await openFrom(await sealTo(_upTo(5), [ahead.publicArmored], a), a.publicArmored, ahead), _upTo(5));
      expect(await openFrom(await sealTo(_upTo(5), [a.publicArmored], ahead), ahead.publicArmored, a), _upTo(5));
      final far = await OwnKey.generate(now: now + 900000);
      await expectLater(sealTo(_upTo(5), [far.publicArmored], a), refused);
    });
  });
}
