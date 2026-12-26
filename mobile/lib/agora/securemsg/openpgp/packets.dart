/// The OpenPGP packets Agora uses (RFC 9580, and RFC 4880 version 4 keys): packet framing, public keys, signatures.
/// Written after the server's strict reader (services/agora/modules/securemsg/pgp.py). Anything unknown is refused.
/// The arithmetic comes from `package:cryptography` (Ed25519) and `package:pointycastle` (RSA, ECDSA), never from here.
library;

import 'dart:typed_data';

import 'package:crypto/crypto.dart' as h;
import 'package:cryptography/cryptography.dart' show Ed25519, KeyPairType, Signature, SimplePublicKey;
import 'package:pointycastle/export.dart' as pc;

import 'bytes.dart';

abstract final class Tag {
  static const pkesk = 1, signature = 2, onePass = 4, secretKey = 5, publicKey = 6, secretSubkey = 7,
    literal = 11, userId = 13, publicSubkey = 14, seipd = 18, padding = 21;
}

abstract final class Alg {
  static const rsa = 1, ecdh = 18, ecdsa = 19, eddsaLegacy = 22, x25519 = 25, x448 = 26, ed25519 = 27, ed448 = 28;
  static const signing = {rsa, ecdsa, eddsaLegacy, ed25519};
  static const encryption = {rsa, ecdh, x25519};
}

const _rawLength = {Alg.x25519: 32, Alg.x448: 56, Alg.ed25519: 32, Alg.ed448: 57};
const oidEd25519 = '2b06010401da470f01';
const oidCv25519 = '2b060104019755010501';
final Map<String, pc.ECDomainParameters> nistCurves = {
  '2a8648ce3d030107': pc.ECCurve_secp256r1(),
  '2b81040022': pc.ECCurve_secp384r1(),
  '2b81040023': pc.ECCurve_secp521r1(),
};

/// OpenPGP hash id -> digest, version 6 salt length, DER prefix for RSA. SHA-1, MD5, RIPEMD and SHA-224 are refused.
final Map<int, ({pc.Digest Function() digest, int salt, String oid})> hashes = {
  8: (digest: pc.SHA256Digest.new, salt: 16, oid: '0609608648016503040201'),
  9: (digest: pc.SHA384Digest.new, salt: 24, oid: '0609608648016503040202'),
  10: (digest: pc.SHA512Digest.new, salt: 32, oid: '0609608648016503040203'),
  12: (digest: () => pc.SHA3Digest(256), salt: 16, oid: '0609608648016503040208'),
  14: (digest: () => pc.SHA3Digest(512), salt: 32, oid: '060960864801650304020a'),
};

Uint8List _digest(int hashId, Uint8List data) => switch (hashId) {
  8 => Uint8List.fromList(h.sha256.convert(data).bytes),
  10 => Uint8List.fromList(h.sha512.convert(data).bytes),
  _ => hashes[hashId]!.digest().process(data),
};

typedef Packet = ({int tag, Uint8List body});

(int, bool) _newLength(ByteReader r) {
  final first = r.num(1);
  if (first < 192) return (first, false);
  if (first < 224) return (((first - 192) << 8) + r.num(1) + 192, false);
  if (first == 255) return (r.num(4), false);
  return (1 << (first & 0x1f), true);
}

/// Splits [data] into packets. Partial lengths are for data packets only, as the standard says.
List<Packet> readPackets(Uint8List data, {int max = 200}) {
  final r = ByteReader(data);
  final out = <Packet>[];
  while (!r.done) {
    if (out.length >= max) throw const PgpError('too many packets');
    final head = r.num(1);
    if (head & 0x80 == 0) throw const PgpError('not a packet');
    final int tag;
    final Uint8List body;
    if (head & 0x40 != 0) {
      tag = head & 0x3f;
      var (n, partial) = _newLength(r);
      if (partial && ((tag != Tag.seipd && tag != Tag.literal) || n < 512)) throw const PgpError('bad packet length');
      final chunks = [r.take(n)];
      while (partial) {
        (n, partial) = _newLength(r);
        chunks.add(r.take(n));
      }
      body = chunks.length == 1 ? chunks.single : cat(chunks);
    } else {
      tag = (head >> 2) & 0x0f;
      final kind = head & 3;
      if (kind == 3) throw const PgpError('bad packet length');
      body = r.take(r.num(1 << kind));
    }
    out.add((tag: tag, body: body));
  }
  if (out.isEmpty) throw const PgpError('empty');
  return out;
}

Uint8List writePacket(int tag, List<int> body) {
  final n = body.length;
  final length = n < 192 ? [n]
    : n < 8384 ? [((n - 192) >> 8) + 192, (n - 192) & 0xff]
    : [255, ...be(n, 4)];
  return cat([[0xC0 | tag], length, body]);
}

/// A public key or subkey packet.
class PublicPart {
  PublicPart._(this.version, this.created, this.alg, this.body, this.numbers, this.kdf);

  final int version;

  /// Unix seconds.
  final int created;
  final int alg;
  final Uint8List body;

  /// RSA: n, e. Curves: OID, point. X25519/Ed25519 and the 448 kinds: the raw key.
  final List<Uint8List> numbers;

  /// ECDH only: (hash id, cipher id) for its key derivation.
  final (int, int)? kdf;

  /// Reads the public fields at the start of [r]; what follows (a secret key's private part) is left unread.
  static PublicPart read(ByteReader r) {
    final start = r.pos;
    final version = r.num(1);
    if (version != 4 && version != 6) throw const PgpError('only version 4 and 6 keys are accepted');
    final created = r.num(4);
    final alg = r.num(1);
    final length = version == 6 ? r.num(4) : null;
    final from = r.pos;
    final numbers = <Uint8List>[];
    (int, int)? kdf;
    switch (alg) {
      case Alg.rsa:
        numbers..add(r.mpi())..add(r.mpi());
      case Alg.ecdsa || Alg.eddsaLegacy || Alg.ecdh:
        if (version == 6 && alg == Alg.eddsaLegacy) throw const PgpError('not allowed in version 6');
        numbers..add(r.take(r.num(1)))..add(r.mpi());
        if (alg == Alg.ecdh) {
          final k = r.take(r.num(1));
          if (k.length != 3 || k[0] != 1) throw const PgpError('unknown key derivation');
          kdf = (k[1], k[2]);
        }
      default:
        final n = _rawLength[alg];
        if (n == null) throw const PgpError('an old or unknown type of key');
        numbers.add(r.take(n));
    }
    if (length != null && r.pos - from != length) throw const PgpError('the key is damaged');
    return PublicPart._(version, created, alg, Uint8List.sublistView(r.data, start, r.pos), numbers, kdf);
  }

  static PublicPart parse(Uint8List body) {
    final r = ByteReader(body);
    final k = read(r);
    r.end();
    return k;
  }

  late final Uint8List hashedForm = version == 4
    ? cat([[0x99], be(body.length, 2), body]) : cat([[0x9b], be(body.length, 4), body]);

  late final Uint8List fingerprintBytes = Uint8List.fromList(
    (version == 4 ? h.sha1 : h.sha256).convert(hashedForm).bytes);

  /// Uppercase hex.
  late final String fingerprint = hexOf(fingerprintBytes).toUpperCase();

  Uint8List get keyId => version == 4 ? fingerprintBytes.sublist(12) : fingerprintBytes.sublist(0, 8);

  /// Why this kind of key cannot be used on the phone, or null.
  String? get problem {
    if (alg == Alg.rsa) {
      final n = bigOf(numbers[0]), e = bigOf(numbers[1]);
      return n.bitLength < 3072 || n.bitLength > 16384 || n.isEven || e < BigInt.from(65537) || e.isEven || e.bitLength > 64
        ? 'weak RSA key' : null;
    }
    final curve = hexOf(numbers[0]);
    return switch (alg) {
      Alg.x25519 || Alg.ed25519 => null,
      Alg.eddsaLegacy => curve == oidEd25519 && numbers[1].length == 33 && numbers[1][0] == 0x40 ? null : 'unknown curve',
      Alg.ecdh when curve == oidCv25519 => numbers[1].length == 33 && numbers[1][0] == 0x40 && _kdfOk ? null : 'unknown curve',
      Alg.ecdh => nistCurves.containsKey(curve) && _kdfOk && nistPoint(curve, numbers[1]) != null ? null : 'unknown curve',
      Alg.ecdsa => nistCurves.containsKey(curve) && nistPoint(curve, numbers[1]) != null ? null : 'unknown curve',
      _ => 'a kind of key the phone cannot use',
    };
  }

  bool get _kdfOk => kdf != null && const {8, 9, 10}.contains(kdf!.$1) && const {7, 8, 9}.contains(kdf!.$2);
}

/// An uncompressed point that really lies on the curve, or null.
pc.ECPoint? nistPoint(String oid, Uint8List encoded) {
  final curve = nistCurves[oid]!.curve;
  if (encoded.length != 2 * ((curve.fieldSize + 7) ~/ 8) + 1 || encoded[0] != 4) return null;
  final p = curve.decodePoint(encoded);
  if (p == null || p.isInfinity) return null;
  final x = p.x!, y = p.y!;
  return y * y == (x * x + curve.a!) * x + curve.b! ? p : null;
}

typedef Subpacket = ({int type, bool critical, Uint8List data});

class SignaturePart {
  SignaturePart._({required this.version, required this.kind, required this.alg, required this.hashId,
    required this.hashedPart, required this.left16, required this.salt, required this.raw,
    required this.hashed, required this.unhashed});

  final int version, kind, alg, hashId;
  final Uint8List hashedPart, left16, salt, raw;
  final List<Subpacket> hashed, unhashed;

  static SignaturePart parse(Uint8List body) {
    final r = ByteReader(body);
    final version = r.num(1);
    if (version != 4 && version != 6) throw const PgpError('unknown signature version');
    final kind = r.num(1), alg = r.num(1), hashId = r.num(1);
    final size = version == 6 ? 4 : 2;
    final hashed = r.take(r.num(size));
    final hashedPart = Uint8List.sublistView(body, 0, r.pos);
    final unhashed = r.take(r.num(size));
    final left16 = r.take(2);
    final salt = version == 6 ? r.take(r.num(1)) : Uint8List(0);
    return SignaturePart._(version: version, kind: kind, alg: alg, hashId: hashId, hashedPart: hashedPart,
      left16: left16, salt: salt, raw: r.rest(), hashed: _subpackets(hashed), unhashed: _subpackets(unhashed));
  }

  static List<Subpacket> _subpackets(Uint8List data) {
    final r = ByteReader(data);
    final out = <Subpacket>[];
    while (!r.done) {
      var n = r.num(1);
      if (n == 255) {
        n = r.num(4);
      } else if (n >= 192) {
        n = ((n - 192) << 8) + r.num(1) + 192;
      }
      if (n < 1) throw const PgpError('bad signature field');
      final t = r.num(1);
      out.add((type: t & 0x7f, critical: t & 0x80 != 0, data: r.take(n - 1)));
    }
    return out;
  }

  /// The signed field of this type, or null. Unsigned fields are never used for a decision.
  Uint8List? sub(int type) {
    final found = [for (final s in hashed) if (s.type == type) s.data];
    if (found.length > 1) throw const PgpError('a signature repeats a field');
    return found.firstOrNull;
  }

  int? number(int type) {
    final v = sub(type);
    if (v == null) return null;
    if (v.length != 4) throw const PgpError('bad signature field');
    return ByteReader(v).num(4);
  }

  int get created => number(2) ?? (throw const PgpError('a signature has no date'));

  /// Bits of the key-usage field (27): 0x02 sign, 0x0C encrypt.
  int get flags => sub(27)?.firstOrNull ?? 0;

  /// A signed field that must be understood, and is not.
  bool get _hasUnknownDemand => hashed.any((s) => s.critical && !_understood.contains(s.type));
  static const _understood = {2, 3, 7, 9, 11, 16, 20, 21, 22, 23, 25, 27, 29, 30, 32, 33, 34, 35, 39};

  /// Valid at [at] (unix seconds)? [ahead]: how far a clock may run ahead of ours.
  bool inDate(int at, {int ahead = 300}) {
    final ends = number(3) ?? 0;
    return created <= at + ahead && !(ends > 0 && created + ends <= at);
  }
}

Uint8List _preimage(SignaturePart s, Uint8List signed) =>
  cat([s.salt, signed, s.hashedPart, [s.version, 0xff], be(s.hashedPart.length, 4)]);

/// Is [sig] a valid signature by [key] over [signed] (the data for its kind, before the trailer)?
Future<bool> verifySignature(PublicPart key, SignaturePart sig, Uint8List signed) async {
  final hash = hashes[sig.hashId];
  if (hash == null || sig.version != key.version || sig.alg != key.alg || key.problem != null || sig._hasUnknownDemand
      || (sig.version == 6 && sig.salt.length != hash.salt)) {
    return false;
  }
  final issuer = sig.sub(33);
  if (issuer != null && !sameBytes(issuer, [key.version, ...key.fingerprintBytes])) return false;
  final message = _preimage(sig, signed);
  final digest = _digest(sig.hashId, message);
  if (!sameBytes(digest.sublist(0, 2), sig.left16)) return false;
  try {
    final r = ByteReader(sig.raw);
    switch (key.alg) {
      case Alg.ed25519:
        return sig.raw.length == 64 && await _ed25519(key.numbers[0], sig.raw, digest);
      case Alg.eddsaLegacy:
        final a = r.mpi(), b = r.mpi();
        r.end();
        if (a.length > 32 || b.length > 32) return false;
        return await _ed25519(key.numbers[1].sublist(1), cat([Uint8List(32 - a.length), a, Uint8List(32 - b.length), b]), digest);
      case Alg.rsa:
        final n = bigOf(key.numbers[0]);
        final s = bigBytes(bigOf(r.mpi()), (n.bitLength + 7) ~/ 8);
        r.end();
        return (pc.RSASigner(hash.digest(), hash.oid)
          ..init(false, pc.PublicKeyParameter<pc.RSAPublicKey>(pc.RSAPublicKey(n, bigOf(key.numbers[1])))))
          .verifySignature(message, pc.RSASignature(s));
      case Alg.ecdsa:
        final a = bigOf(r.mpi()), b = bigOf(r.mpi());
        r.end();
        final oid = hexOf(key.numbers[0]);
        return (pc.ECDSASigner(hash.digest())
          ..init(false, pc.PublicKeyParameter<pc.ECPublicKey>(pc.ECPublicKey(nistPoint(oid, key.numbers[1]), nistCurves[oid]))))
          .verifySignature(message, pc.ECSignature(a, b));
    }
  } on PgpError {
    return false;
  } on ArgumentError {
    return false;
  }
  return false;
}

Future<bool> _ed25519(List<int> key, List<int> signature, List<int> message) => Ed25519().verify(message,
  signature: Signature(signature, publicKey: SimplePublicKey(key, type: KeyPairType.ed25519)));

/// A signed field for [makeSignature].
Uint8List subpacket(int type, List<int> data, {bool critical = false}) {
  final n = data.length + 1;
  return cat([n < 192 ? [n] : [255, ...be(n, 4)], [critical ? type | 0x80 : type], data]);
}

/// A version 6 Ed25519/SHA-512 signature packet body. [sign] returns the 64-byte signature of a digest.
Future<Uint8List> makeSignature({required int kind, required Uint8List signed, required List<Uint8List> fields,
    required Future<List<int>> Function(Uint8List digest) sign, Uint8List? salt}) async {
  final s = salt ?? randomBytes(32);
  final hashed = cat(fields);
  final hashedPart = cat([[6, kind, Alg.ed25519, 10], be(hashed.length, 4), hashed]);
  final digest = _digest(10, cat([s, signed, hashedPart, [6, 0xff], be(hashedPart.length, 4)]));
  return cat([hashedPart, be(0, 4), digest.sublist(0, 2), [32], s, await sign(digest)]);
}
