/// OpenPGP keys: other people's (any kind the server accepts, except the rare 448-bit curves) and this phone's own,
/// which is always a version 6 Ed25519 key with an X25519 part, the same as the web client makes.
library;

import 'dart:convert';
import 'dart:typed_data';

import 'package:cryptography/cryptography.dart' show Ed25519, SimpleKeyPair, X25519;

import 'bytes.dart';
import 'packets.dart';

const neutralUserId = 'Agora member';
const _sign = 0x02, _encrypt = 0x0c;

int nowSeconds([int? ms]) => (ms ?? DateTime.now().millisecondsSinceEpoch) ~/ 1000;

/// What a key can do at a given moment.
class KeyUse {
  KeyUse({required this.signers, required this.encryptTo, required this.expires, required this.aead, required this.aes256});

  /// The parts that may sign.
  final List<PublicPart> signers;

  /// The part messages are encrypted to.
  final PublicPart encryptTo;

  /// Unix seconds, or null.
  final int? expires;

  /// Can read version 2 encrypted data (AEAD).
  final bool aead;
  final ({bool ocb, bool cfb}) aes256;
}

typedef _Signed = (PublicPart, List<SignaturePart>);

/// A public key whose own signatures were all checked.
class PgpKey {
  PgpKey._(this.primary, this._direct, this._certs, this._subkeys);

  final PublicPart primary;
  final List<SignaturePart> _direct, _certs;
  final List<_Signed> _subkeys;

  String get fingerprint => primary.fingerprint;

  static final _cache = <String, PgpKey>{};

  /// Reads and checks one armored public key. Throws [PgpError].
  static Future<PgpKey> read(String armored) async {
    if (_cache[armored] case final known?) return known;
    final key = await _read(armored);
    if (_cache.length > 200) _cache.clear();
    return _cache[armored] = key;
  }

  static Future<PgpKey> _read(String armored) async {
    if (armored.length > 64000) throw const PgpError('too large');
    return _fromPackets(readPackets(dearmor(armored, 'PUBLIC KEY BLOCK'), max: 60));
  }

  static Future<PgpKey> _fromPackets(List<Packet> packets) async {
    if (packets.first.tag != Tag.publicKey) throw const PgpError('not a public key');
    final primary = PublicPart.parse(packets.first.body);
    final direct = <SignaturePart>[], certs = <SignaturePart>[];
    final subkeys = <_Signed>[];
    Uint8List? user;
    for (final p in packets.skip(1)) {
      switch (p.tag) {
        case Tag.signature:
          (subkeys.isNotEmpty ? subkeys.last.$2 : user != null ? certs : direct).add(SignaturePart.parse(p.body));
        case Tag.userId when user == null && subkeys.isEmpty:
          user = p.body;
        case Tag.publicSubkey:
          subkeys.add((PublicPart.parse(p.body), []));
        case Tag.padding:
          break;
        default:
          throw const PgpError('the key has unexpected parts');
      }
    }
    final base = primary.hashedForm;
    Future<void> need(SignaturePart s, Uint8List data) async {
      if (!await verifySignature(primary, s, data)) throw const PgpError('a signature in the key does not check out');
    }
    if (direct.any((s) => s.kind == 0x20)) throw const PgpError('revoked');
    for (final s in direct) {
      if (s.kind != 0x1f) throw const PgpError('the key has unexpected parts');
      await need(s, base);
    }
    for (final s in certs) {
      if (s.kind < 0x10 || s.kind > 0x13) throw const PgpError('the key has unexpected parts');
      await need(s, cat([base, [0xb4], be(user!.length, 4), user]));
    }
    for (final (sub, sigs) in subkeys) {
      if (sub.version != primary.version) throw const PgpError('the key mixes versions');
      for (final s in sigs) {
        if (s.kind != 0x18 && s.kind != 0x28) throw const PgpError('the key has unexpected parts');
        await need(s, cat([base, sub.hashedForm]));
        if (s.kind == 0x18 && s.flags & _sign != 0 && !await _bindsBack(primary, sub, s)) {
          throw const PgpError('a signing part does not check out');
        }
      }
    }
    return PgpKey._(primary, direct, certs, subkeys);
  }

  /// A signing part must itself confirm that it belongs to the primary key.
  static Future<bool> _bindsBack(PublicPart primary, PublicPart sub, SignaturePart s) async {
    final inner = [for (final x in [...s.hashed, ...s.unhashed]) if (x.type == 32) x.data];
    if (inner.length != 1) return false;
    final back = SignaturePart.parse(inner.single);
    return back.kind == 0x19 && await verifySignature(sub, back, cat([primary.hashedForm, sub.hashedForm]));
  }

  static SignaturePart? _newest(List<SignaturePart> sigs, int at) {
    SignaturePart? best;
    for (final s in sigs) {
      if (s.inDate(at) && (best == null || s.created >= best.created)) best = s;
    }
    return best;
  }

  /// What the key can do at [at] (unix seconds). Throws [PgpError] when it cannot be used then.
  KeyUse useAt(int at) {
    if (primary.created > at + 300) throw const PgpError('dated in the future');
    final direct = _newest(_direct, at), cert = _newest(_certs, at);
    final main = primary.version == 6 ? direct : cert;
    if (main == null) throw const PgpError('not signed by itself');
    const never = 0x7fffffffffff;
    int end(PublicPart k, SignaturePart? s) {
      final seconds = s?.number(9) ?? 0;
      return seconds > 0 ? k.created + seconds : never;
    }
    var expires = end(primary, main);
    for (final s in [direct, cert]) {
      final e = end(primary, s);
      if (e < expires) expires = e;
    }
    if (expires <= at) throw const PgpError('expired');
    if (primary.problem case final String p) throw PgpError(p);
    final signers = [if (Alg.signing.contains(primary.alg) && main.flags & _sign != 0) primary];
    PublicPart? encryptTo;
    var encEnd = never;
    for (final (sub, sigs) in _subkeys) {
      final s = _newest(sigs, at);
      if (s == null || sub.created > at + 300 || sigs.any((x) => x.kind == 0x28) || end(sub, s) <= at || sub.problem != null) continue;
      if (s.flags & _sign != 0 && Alg.signing.contains(sub.alg)) signers.add(sub);
      if (s.flags & _encrypt != 0 && Alg.encryption.contains(sub.alg) && (encryptTo == null || sub.created >= encryptTo.created)) {
        encryptTo = sub;
        encEnd = end(sub, s);
      }
    }
    if (signers.isEmpty || encryptTo == null) throw const PgpError('cannot both sign and receive');
    if (encEnd < expires) expires = encEnd;
    final features = main.sub(30)?.firstOrNull ?? 0;
    final suites = main.sub(39) ?? Uint8List(0);
    return KeyUse(signers: signers, encryptTo: encryptTo, expires: expires == never ? null : expires, aead: features & 0x08 != 0,
      aes256: (ocb: [for (var i = 0; i + 1 < suites.length; i += 2) (suites[i], suites[i + 1])].contains((9, 2)),
        cfb: main.sub(11)?.contains(9) ?? false));
  }
}

/// The fingerprint computed from the key itself; no signature is checked.
String fingerprintOf(String armoredPublic) {
  final p = readPackets(dearmor(armoredPublic, 'PUBLIC KEY BLOCK'), max: 60).first;
  if (p.tag != Tag.publicKey) throw const PgpError('not a public key');
  return PublicPart.parse(p.body).fingerprint;
}

/// This phone's key pair.
class OwnKey {
  OwnKey._(this.primary, this.encryption, this._signing, this._opening, this.privateArmored, this.publicArmored);

  final PublicPart primary;
  final PublicPart encryption;
  final SimpleKeyPair _signing;
  final SimpleKeyPair _opening;

  /// The private key block, without a passphrase of its own: it is only ever stored inside the sealed archive.
  final String privateArmored;
  final String publicArmored;

  String get fingerprint => primary.fingerprint;

  Future<List<int>> signDigest(Uint8List digest) async => (await Ed25519().sign(digest, keyPair: _signing)).bytes;

  SimpleKeyPair get opening => _opening;

  /// Fields every signature of ours carries: its date and which key made it.
  List<Uint8List> stamp(int seconds) => [subpacket(2, be(seconds, 4), critical: true),
    subpacket(33, [primary.version, ...primary.fingerprintBytes])];

  /// Makes a key like the web client's: version 6, Ed25519 and X25519, AEAD, no expiry, no name.
  static Future<OwnKey> generate({int? now}) async {
    final created = nowSeconds(now);
    final seed = randomBytes(32), dh = randomBytes(32);
    final signing = await Ed25519().newKeyPairFromSeed(seed);
    final opening = await X25519().newKeyPairFromSeed(dh);
    Uint8List body(int alg, List<int> pub) => cat([[6], be(created, 4), [alg], be(32, 4), pub]);
    final primary = PublicPart.parse(body(Alg.ed25519, (await signing.extractPublicKey()).bytes));
    final sub = PublicPart.parse(body(Alg.x25519, (await opening.extractPublicKey()).bytes));
    Future<List<int>> sign(Uint8List d) async => (await Ed25519().sign(d, keyPair: signing)).bytes;
    final stamp = [subpacket(2, be(created, 4), critical: true), subpacket(33, [6, ...primary.fingerprintBytes])];
    final direct = await makeSignature(kind: 0x1f, signed: primary.hashedForm, sign: sign, fields: [...stamp,
      subpacket(27, [0x03], critical: true), // certify and sign
      subpacket(11, [9, 7]), // AES-256, AES-128
      subpacket(21, [10, 8]), // SHA-512, SHA-256
      subpacket(22, [0]), // no compression
      subpacket(30, [0x09]), // reads version 1 and version 2 encrypted data
      subpacket(39, [9, 2, 7, 2])]); // AES-256 and AES-128 with OCB
    final user = utf8.encode(neutralUserId);
    final cert = await makeSignature(kind: 0x13, sign: sign, fields: [...stamp, subpacket(25, [1])],
      signed: cat([primary.hashedForm, [0xb4], be(user.length, 4), user]));
    final binding = await makeSignature(kind: 0x18, sign: sign, fields: [...stamp, subpacket(27, [0x0c], critical: true)],
      signed: cat([primary.hashedForm, sub.hashedForm]));
    final block = cat([
      writePacket(Tag.secretKey, cat([primary.body, [0], seed])), writePacket(Tag.signature, direct),
      writePacket(Tag.userId, user), writePacket(Tag.signature, cert),
      writePacket(Tag.secretSubkey, cat([sub.body, [0], dh])), writePacket(Tag.signature, binding)]);
    return read(armor('PRIVATE KEY BLOCK', block));
  }

  /// Reads a key made here or by the web client. Anything else (a key brought from another program, or one with a
  /// passphrase of its own) is refused: throws [PgpError].
  static Future<OwnKey> read(String armored) async {
    final packets = readPackets(dearmor(armored, 'PRIVATE KEY BLOCK'), max: 20);
    final public = BytesBuilder();
    final secret = <int, (PublicPart, Uint8List)>{};
    for (final p in packets) {
      if (p.tag == Tag.secretKey || p.tag == Tag.secretSubkey) {
        final r = ByteReader(p.body);
        final part = PublicPart.read(r);
        final want = p.tag == Tag.secretKey ? Alg.ed25519 : Alg.x25519;
        if (part.version != 6 || part.alg != want || secret.containsKey(p.tag)) throw const PgpError('not a key made in Agora');
        if (r.num(1) != 0) throw const PgpError('the key has a passphrase');
        secret[p.tag] = (part, Uint8List.fromList(r.take(32)));
        r.end();
        public.add(writePacket(p.tag == Tag.secretKey ? Tag.publicKey : Tag.publicSubkey, part.body));
      } else {
        public.add(writePacket(p.tag, p.body));
      }
    }
    final a = secret[Tag.secretKey], b = secret[Tag.secretSubkey];
    if (a == null || b == null) throw const PgpError('part of the key is missing');
    final signing = await Ed25519().newKeyPairFromSeed(a.$2);
    final opening = await X25519().newKeyPairFromSeed(b.$2);
    if (!sameBytes((await signing.extractPublicKey()).bytes, a.$1.numbers[0])
        || !sameBytes((await opening.extractPublicKey()).bytes, b.$1.numbers[0])) {
      throw const PgpError('the private and public parts do not belong together');
    }
    final publicArmored = armor('PUBLIC KEY BLOCK', public.toBytes());
    await PgpKey.read(publicArmored);
    return OwnKey._(a.$1, b.$1, signing, opening, armored, publicArmored);
  }
}
