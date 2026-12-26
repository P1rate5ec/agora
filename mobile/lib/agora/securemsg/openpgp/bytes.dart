/// Reading bytes strictly: every length is checked, and nothing may be left over unread.
library;

import 'dart:convert';
import 'dart:typed_data';

import 'package:cryptography/cryptography.dart' show SecretKeyData;

/// The data is malformed, or uses something this reader does not accept.
class PgpError implements Exception {
  const PgpError(this.message);

  final String message;

  @override
  String toString() => 'PgpError: $message';
}

Uint8List cat(Iterable<List<int>> parts) {
  final out = BytesBuilder(copy: false);
  for (final p in parts) {
    out.add(p);
  }
  return out.toBytes();
}

/// [n] as a big-endian number of [size] bytes.
Uint8List be(int n, int size) {
  final out = Uint8List(size);
  for (var i = size - 1, v = n; i >= 0; i--, v >>= 8) {
    out[i] = v & 0xff;
  }
  return out;
}

String hexOf(List<int> b) => [for (final x in b) x.toRadixString(16).padLeft(2, '0')].join();

Uint8List unhex(String s) => Uint8List.fromList(
  [for (var i = 0; i < s.length; i += 2) int.parse(s.substring(i, i + 2), radix: 16)]);

/// From the operating system's random source (`Random.secure`).
Uint8List randomBytes(int n) => Uint8List.fromList(SecretKeyData.random(length: n).bytes);

/// Compares without stopping at the first difference.
bool sameBytes(List<int> a, List<int> b) {
  if (a.length != b.length) return false;
  var diff = 0;
  for (var i = 0; i < a.length; i++) {
    diff |= a[i] ^ b[i];
  }
  return diff == 0;
}

BigInt bigOf(List<int> b) => b.isEmpty ? BigInt.zero : BigInt.parse(hexOf(b), radix: 16);

/// [n] in exactly [size] bytes.
Uint8List bigBytes(BigInt n, int size) {
  final h = n.toRadixString(16).padLeft(size * 2, '0');
  if (h.length > size * 2) throw const PgpError('number too large');
  return unhex(h);
}

class ByteReader {
  ByteReader(this.data);

  final Uint8List data;
  int pos = 0;

  bool get done => pos >= data.length;

  Uint8List take(int n) {
    if (n < 0 || n > data.length - pos) throw const PgpError('cut short');
    pos += n;
    return Uint8List.sublistView(data, pos - n, pos);
  }

  int num(int n) => take(n).fold(0, (v, b) => (v << 8) | b);

  Uint8List rest() => take(data.length - pos);

  /// A multiprecision integer; its bit count must be exact.
  Uint8List mpi() {
    final bits = num(2);
    final raw = take((bits + 7) ~/ 8);
    if (bits > 0 && raw[0].bitLength + (raw.length - 1) * 8 != bits) throw const PgpError('bad number');
    return raw;
  }

  void end() {
    if (!done) throw const PgpError('unexpected extra data');
  }
}

Uint8List mpiOf(List<int> raw) {
  var i = 0;
  while (i < raw.length && raw[i] == 0) {
    i++;
  }
  final v = raw.sublist(i);
  return cat([be(v.isEmpty ? 0 : v[0].bitLength + (v.length - 1) * 8, 2), v]);
}

int _crc24(List<int> data) {
  var crc = 0xB704CE;
  for (final b in data) {
    crc ^= b << 16;
    for (var i = 0; i < 8; i++) {
      crc <<= 1;
      if (crc & 0x1000000 != 0) crc ^= 0x1864CFB;
    }
  }
  return crc & 0xFFFFFF;
}

/// One armored block without headers or checksum (RFC 9580 section 6 makes the checksum optional).
String armor(String kind, List<int> data) {
  final b = base64.encode(data);
  final lines = [for (var i = 0; i < b.length; i += 64) b.substring(i, i + 64 > b.length ? b.length : i + 64)];
  return '-----BEGIN PGP $kind-----\n\n${lines.join('\n')}\n-----END PGP $kind-----\n';
}

final _b64 = RegExp(r'^[A-Za-z0-9+/]+={0,2}$');

/// The bytes of exactly one armored block of [kind], as strict as the server's reader (services pgp.py `dearmor`):
/// no headers, no other text, one spelling only.
Uint8List dearmor(String text, String kind) {
  final lines = [for (final l in text.trim().split('\n')) l.replaceFirst(RegExp(r'[ \t\r]+$'), '')];
  if (lines.length < 4 || lines.first != '-----BEGIN PGP $kind-----' || lines.last != '-----END PGP $kind-----') {
    throw PgpError('expected one PGP $kind block');
  }
  if (lines[1].isNotEmpty) throw const PgpError('armor headers are not accepted');
  final body = [for (final l in lines.sublist(2, lines.length - 1)) if (l.isNotEmpty) l];
  final crc = body.isNotEmpty && body.last.startsWith('=') ? body.removeLast().substring(1) : null;
  final joined = body.join();
  if (joined.isEmpty || joined.length % 4 != 0 || !_b64.hasMatch(joined)
      || body.take(body.length - 1).any((l) => l.length > 76 || l.contains('='))) {
    throw const PgpError('the PGP block is damaged');
  }
  final Uint8List data;
  final Uint8List? want;
  try {
    data = base64.decode(joined);
    want = crc == null ? null : base64.decode(crc);
  } on FormatException {
    throw const PgpError('the PGP block is damaged');
  }
  if (base64.encode(data) != joined || (want != null && !sameBytes(want, be(_crc24(data), 3)))) {
    throw const PgpError('the PGP block is damaged');
  }
  return data;
}
