/// Signing-then-encrypting one binary message to pinned keys, opening one, and detached proofs. The layout written is
/// what openpgp.js writes for Agora: session keys, then one integrity-protected packet holding exactly a one-pass
/// signature, the text, and the signature. The same layout, and nothing else, is accepted.
library;

import 'dart:typed_data';

import 'package:crypto/crypto.dart' as h;
import 'package:cryptography/cryptography.dart' show Hkdf, Hmac, KeyPairType, SecretKey, SimplePublicKey, X25519;
import 'package:pointycastle/export.dart' as pc;

import 'bytes.dart';
import 'key_wrap.dart';
import 'keys.dart';
import 'ocb.dart';
import 'packets.dart';

const _aes = {7: 16, 8: 24, 9: 32};
const _ocb = 2;
const _chunkOctet = 12; // chunks of 2^18 bytes, as openpgp.js
const _ahead = 300; // the other person's clock may run up to five minutes ahead

/// Signs [data] with [me], then encrypts it to exactly the given armored public keys.
Future<String> sealTo(Uint8List data, List<String> publicKeys, OwnKey me, {int? now}) async {
  if (publicKeys.isEmpty) throw const PgpError('nobody to encrypt to');
  final clock = nowSeconds(now);
  // Never dated before the key that signs: other programs would call the signature older than its key.
  final born = me.primary.created;
  final at = born > clock && born <= clock + _ahead ? born : clock;
  final uses = [for (final k in publicKeys) (await PgpKey.read(k)).useAt(at)];
  final salt = randomBytes(32);
  final signature = await makeSignature(kind: 0, signed: data, fields: me.stamp(at), sign: me.signDigest, salt: salt);
  final inner = cat([
    writePacket(Tag.onePass, cat([[6, 0, 10, Alg.ed25519, 32], salt, me.primary.fingerprintBytes, [1]])),
    writePacket(Tag.literal, cat([[0x62, 0], be(0, 4), data])),
    writePacket(Tag.signature, signature)]);
  final aead = uses.every((u) => u.aead);
  final cipher = uses.every((u) => aead ? u.aes256.ocb : u.aes256.cfb) ? 9 : 7;
  final key = randomBytes(_aes[cipher]!);
  return armor('MESSAGE', cat([
    for (final u in uses) writePacket(Tag.pkesk, await _lockKey(u.encryptTo, key, cipher, aead)),
    writePacket(Tag.seipd, aead ? await _sealV2(inner, key, cipher) : _sealV1(inner, key))]));
}

/// Opens [armored] with [me] and requires exactly one signature, valid by exactly this pinned key. Throws [PgpError].
Future<Uint8List> openFrom(String armored, String senderKey, OwnKey me, {int? now}) async {
  final at = nowSeconds(now);
  final packets = readPackets(dearmor(armored, 'MESSAGE'), max: 101);
  final data = packets.removeLast();
  if (data.tag != Tag.seipd || packets.isEmpty || packets.any((p) => p.tag != Tag.pkesk)) throw const PgpError('not an encrypted message');
  final version = ByteReader(data.body).num(1);
  if (version != 1 && version != 2) throw const PgpError('unknown kind of encryption');
  final mine = [for (final p in packets) ?await _unlockKey(p.body, me, version)];
  if (mine.length != 1) throw const PgpError('not encrypted to this device');
  final (key, cipher) = mine.single;
  final Uint8List inner;
  if (version == 2) {
    inner = await _openV2(data.body, key);
  } else {
    if (_aes[cipher] != key.length) throw const PgpError('bad session key');
    inner = _openV1(data.body, key);
  }
  final parts = readPackets(inner, max: 4);
  if (parts.length < 3 || parts[0].tag != Tag.onePass || parts[1].tag != Tag.literal || parts[2].tag != Tag.signature
      || (parts.length == 4 && parts[3].tag != Tag.padding)) {
    throw const PgpError('not one signed text');
  }
  final text = ByteReader(parts[1].body);
  if (text.num(1) != 0x62 || text.num(1) != 0) throw const PgpError('not one signed text');
  text.take(4);
  final body = text.rest();
  final sig = SignaturePart.parse(parts[2].body);
  final ops = ByteReader(parts[0].body);
  if (ops.num(1) != (sig.version == 6 ? 6 : 3) || ops.num(1) != sig.kind || ops.num(1) != sig.hashId || ops.num(1) != sig.alg
      || (sig.version == 6 && !sameBytes(ops.take(ops.num(1)), sig.salt))) {
    throw const PgpError('bad signature');
  }
  final issuer = ops.take(sig.version == 6 ? 32 : 8);
  if (ops.num(1) != 1 || !ops.done) throw const PgpError('bad signature');
  final signer = await _checkSignature(sig, body, await PgpKey.read(senderKey), at);
  if (!sameBytes(issuer, sig.version == 6 ? signer.fingerprintBytes : signer.keyId)) throw const PgpError('bad signature');
  final meant = [for (final s in sig.hashed) if (s.type == 35) s.data];
  if (meant.isNotEmpty && !meant.any((m) => sameBytes(m, [6, ...me.primary.fingerprintBytes]))) throw const PgpError('meant for someone else');
  return body;
}

/// The part of [key] that made [sig] over [data], judged at the time of signing. Throws when there is none.
Future<PublicPart> _checkSignature(SignaturePart sig, Uint8List data, PgpKey key, int at) async {
  if (sig.kind != 0 || !sig.inDate(at, ahead: _ahead)) throw const PgpError('bad signature');
  for (final s in key.useAt(sig.created).signers) {
    if (await verifySignature(s, sig, data)) return s;
  }
  throw const PgpError('bad signature');
}

/// A detached signature over a statement this app wrote itself (never text supplied by the server).
Future<String> signStatement(List<int> statement, OwnKey me, {int? now}) async => armor('SIGNATURE', writePacket(Tag.signature,
  await makeSignature(kind: 0, signed: Uint8List.fromList(statement), fields: me.stamp(nowSeconds(now)), sign: me.signDigest)));

Future<bool> checkStatement(List<int> statement, String signature, String publicKey, {int? now}) async {
  try {
    final p = readPackets(dearmor(signature, 'SIGNATURE'), max: 2);
    if (p.length != 1 || p.single.tag != Tag.signature) return false;
    await _checkSignature(SignaturePart.parse(p.single.body), Uint8List.fromList(statement), await PgpKey.read(publicKey), nowSeconds(now));
    return true;
  } on PgpError {
    return false;
  }
}

// ---------------------------------------------------------------- session keys

Uint8List _checked(Uint8List key) {
  final sum = key.fold(0, (a, b) => a + b) & 0xffff;
  return cat([key, be(sum, 2)]);
}

Future<Uint8List> _shared(SimplePublicKey theirs, {OwnKey? mine, List<int>? seed}) async {
  final x = X25519();
  final secret = await x.sharedSecretKey(keyPair: mine?.opening ?? await x.newKeyPairFromSeed(seed!), remotePublicKey: theirs);
  final bytes = Uint8List.fromList(await secret.extractBytes());
  if (bytes.every((b) => b == 0)) throw const PgpError('bad key');
  return bytes;
}

SimplePublicKey _x(List<int> raw) => SimplePublicKey(raw, type: KeyPairType.x25519);

Future<Uint8List> _x25519Kek(List<int> ephemeral, List<int> recipient, List<int> shared) =>
  _hkdf(cat([ephemeral, recipient, shared]), const [], 'OpenPGP X25519'.codeUnits, 16);

Future<Uint8List> _hkdf(List<int> key, List<int> salt, List<int> info, int length) async => Uint8List.fromList(
  await (await Hkdf(hmac: Hmac.sha256(), outputLength: length).deriveKey(secretKey: SecretKey(key), nonce: salt, info: info)).extractBytes());

/// One "public-key encrypted session key" packet body.
Future<Uint8List> _lockKey(PublicPart to, Uint8List key, int cipher, bool aead) async {
  final head = aead ? cat([[6, to.fingerprintBytes.length + 1, to.version], to.fingerprintBytes, [to.alg]])
    : cat([[3], to.keyId, [to.alg]]);
  // Before version 6 the cipher travels with the key.
  final prefix = aead ? const <int>[] : [cipher];
  switch (to.alg) {
    case Alg.x25519:
      final seed = randomBytes(32);
      final eph = (await (await X25519().newKeyPairFromSeed(seed)).extractPublicKey()).bytes;
      final wrapped = aesWrap(await _x25519Kek(eph, to.numbers[0], await _shared(_x(to.numbers[0]), seed: seed)), key);
      return cat([head, eph, [prefix.length + wrapped.length], prefix, wrapped]);
    case Alg.rsa:
      final rsa = pc.PKCS1Encoding(pc.RSAEngine())..init(true, pc.ParametersWithRandom(
        pc.PublicKeyParameter<pc.RSAPublicKey>(pc.RSAPublicKey(bigOf(to.numbers[0]), bigOf(to.numbers[1]))), _random()));
      return cat([head, mpiOf(rsa.process(cat([prefix, _checked(key)])))]);
    case Alg.ecdh:
      final oid = hexOf(to.numbers[0]);
      final Uint8List eph, shared;
      if (oid == oidCv25519) {
        final seed = randomBytes(32);
        eph = cat([[0x40], (await (await X25519().newKeyPairFromSeed(seed)).extractPublicKey()).bytes]);
        shared = await _shared(_x(to.numbers[1].sublist(1)), seed: seed);
      } else {
        final curve = nistCurves[oid]!;
        final pair = (pc.ECKeyGenerator()..init(pc.ParametersWithRandom(pc.ECKeyGeneratorParameters(curve), _random()))).generateKeyPair();
        eph = pair.publicKey.Q!.getEncoded(false);
        shared = bigBytes((pc.ECDHBasicAgreement()..init(pair.privateKey))
          .calculateAgreement(pc.ECPublicKey(nistPoint(oid, to.numbers[1]), curve)), (curve.curve.fieldSize + 7) ~/ 8);
      }
      final (hashId, wrapCipher) = to.kdf!;
      final kek = (hashId == 8 ? h.sha256 : hashId == 9 ? h.sha384 : h.sha512).convert(cat([be(1, 4), shared,
        [to.numbers[0].length], to.numbers[0], [Alg.ecdh, 3, 1, hashId, wrapCipher], 'Anonymous Sender    '.codeUnits, to.fingerprintBytes])).bytes;
      final plain = cat([prefix, _checked(key)]);
      final pad = 8 - plain.length % 8;
      final wrapped = aesWrap(Uint8List.fromList(kek.sublist(0, _aes[wrapCipher]!)), cat([plain, List.filled(pad, pad)]));
      return cat([head, mpiOf(eph), [wrapped.length], wrapped]);
  }
  throw const PgpError('cannot encrypt to this kind of key');
}

pc.SecureRandom _random() => pc.FortunaRandom()..seed(pc.KeyParameter(randomBytes(32)));

/// (session key, cipher or 0 for version 6) when this packet is for [me], null when it is for another device.
Future<(Uint8List, int)?> _unlockKey(Uint8List body, OwnKey me, int dataVersion) async {
  final r = ByteReader(body);
  final version = r.num(1);
  if (version != (dataVersion == 2 ? 6 : 3)) throw const PgpError('mixed kinds of encryption');
  final to = me.encryption;
  if (version == 6) {
    final id = r.take(r.num(1));
    if (!sameBytes(id, [to.version, ...to.fingerprintBytes])) return null;
  } else if (!sameBytes(r.take(8), to.keyId)) {
    return null;
  }
  if (r.num(1) != Alg.x25519) throw const PgpError('bad session key');
  final eph = r.take(32);
  final rest = ByteReader(r.take(r.num(1)));
  r.end();
  final cipher = version == 3 ? rest.num(1) : 0;
  final kek = await _x25519Kek(eph, to.numbers[0], await _shared(_x(eph), mine: me));
  return (aesUnwrap(kek, rest.rest()), cipher);
}

// ---------------------------------------------------------------- the encrypted packet

Future<Uint8List> _sealV2(Uint8List plain, Uint8List key, int cipher) async {
  final salt = randomBytes(32);
  final info = Uint8List.fromList([0xC0 | Tag.seipd, 2, cipher, _ocb, _chunkOctet]);
  return cat([info.sublist(1), salt, await _chunks(plain, key, salt, info, true)]);
}

Future<Uint8List> _openV2(Uint8List body, Uint8List key) async {
  final r = ByteReader(body);
  r.num(1);
  final cipher = r.num(1), mode = r.num(1), chunk = r.num(1);
  if (mode != _ocb || _aes[cipher] != key.length || chunk > 16) throw const PgpError('unknown kind of encryption');
  final salt = r.take(32);
  return _chunks(r.rest(), key, salt, Uint8List.fromList([0xC0 | Tag.seipd, 2, cipher, mode, chunk]), false);
}

/// RFC 9580 section 5.13.2: every chunk is authenticated with its place, and a last tag covers the total length.
Future<Uint8List> _chunks(Uint8List data, Uint8List key, Uint8List salt, Uint8List info, bool seal) async {
  final derived = await _hkdf(key, salt, info, key.length + 7);
  final aes = AesOcb(derived.sublist(0, key.length));
  Uint8List nonce(int i) => cat([derived.sublist(key.length), be(i, 8)]);
  final size = (1 << (info[4] + 6)) + (seal ? 0 : AesOcb.tagLength);
  final end = seal ? data.length : data.length - AesOcb.tagLength;
  if (end < 0) throw const PgpError('cut short');
  final out = <Uint8List>[];
  var i = 0, total = 0;
  for (var at = 0; at < end; at += size, i++) {
    final part = Uint8List.sublistView(data, at, at + size > end ? end : at + size);
    out.add(seal ? aes.encrypt(part, nonce(i), info) : aes.decrypt(part, nonce(i), info));
    total += seal ? part.length : out.last.length;
  }
  final last = cat([info, be(total, 8)]);
  if (seal) {
    out.add(aes.encrypt(Uint8List(0), nonce(i), last));
  } else {
    aes.decrypt(Uint8List.sublistView(data, end), nonce(i), last);
  }
  return cat(out);
}

Uint8List _cfb(bool seal, Uint8List key, Uint8List data) {
  final cipher = pc.CFBBlockCipher(pc.AESEngine(), 16)
    ..init(seal, pc.ParametersWithIV<pc.KeyParameter>(pc.KeyParameter(key), Uint8List(16)));
  final whole = Uint8List((data.length + 15) ~/ 16 * 16)..setAll(0, data);
  for (var i = 0; i < whole.length; i += 16) {
    cipher.processBlock(whole, i, whole, i);
  }
  return Uint8List.sublistView(whole, 0, data.length);
}

/// Version 1 (AES-CFB with a SHA-1 integrity check): only when a recipient's key, brought from an older program,
/// cannot do better. The sender's signature inside covers the text either way.
Uint8List _sealV1(Uint8List plain, Uint8List key) {
  final start = randomBytes(16);
  final text = cat([start, start.sublist(14), plain, const [0xd3, 0x14]]);
  return cat([const [1], _cfb(true, key, cat([text, h.sha1.convert(text).bytes]))]);
}

Uint8List _openV1(Uint8List body, Uint8List key) {
  final plain = _cfb(false, key, Uint8List.sublistView(body, 1));
  if (plain.length < 40) throw const PgpError('cut short');
  final n = plain.length - 20;
  final ok = sameBytes(h.sha1.convert(Uint8List.sublistView(plain, 0, n)).bytes, Uint8List.sublistView(plain, n));
  if (!ok || plain[n - 2] != 0xd3 || plain[n - 1] != 0x14) throw const PgpError('the data was changed');
  return Uint8List.sublistView(plain, 18, n - 2);
}
