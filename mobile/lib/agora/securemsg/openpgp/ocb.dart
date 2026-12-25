/// AES-OCB (RFC 7253) with a 16-byte tag over Pointy Castle's AES. Neither Pointy Castle nor `cryptography` has OCB,
/// and OpenPGP version 6 requires it.
///
/// Based on Dart PG 2.1.0 (https://github.com/web-of-trust/dart-pg, lib/src/cryptor/aead/ocb.dart), itself a port of
/// Bouncy Castle's OCBBlockCipher, reduced from a streaming cipher to whole messages. BSD 3-Clause: the licence text is
/// in licence.dart and on the app's licences page. Checked against RFC 7253 appendix A (with its iterated test),
/// against OpenSSL, and against openpgp.js (test/agora/securemsg).
library;

import 'dart:typed_data';

import 'package:pointycastle/export.dart' show AESEngine, KeyParameter;

import 'bytes.dart';

class AesOcb {
  AesOcb(Uint8List key) {
    _enc.init(true, KeyParameter(key));
    _dec.init(false, KeyParameter(key));
    _enc.processBlock(_lAsterisk, 0, _lAsterisk, 0);
    _lDollar = _double(_lAsterisk);
    _l.add(_double(_lDollar));
  }

  static const tagLength = 16;
  final _enc = AESEngine();
  final _dec = AESEngine();
  final _lAsterisk = Uint8List(16);
  late final Uint8List _lDollar;
  final _l = <Uint8List>[];

  /// Ciphertext followed by the tag.
  Uint8List encrypt(Uint8List plain, Uint8List nonce, Uint8List aad) {
    final out = Uint8List(plain.length + tagLength);
    final checksum = Uint8List(16);
    final offset = _startOffset(nonce);
    final block = Uint8List(16);
    final whole = plain.length ~/ 16;
    for (var i = 0; i < whole; i++) {
      block.setRange(0, 16, plain, i * 16);
      _xor(checksum, block);
      _xor(offset, _lAt(_ntz(i + 1)));
      _xor(block, offset);
      _enc.processBlock(block, 0, block, 0);
      _xor(block, offset);
      out.setRange(i * 16, i * 16 + 16, block);
    }
    final left = plain.length - whole * 16;
    if (left > 0) {
      final pad = _lastPad(offset);
      final last = Uint8List(16)..setRange(0, left, plain, whole * 16);
      last[left] = 0x80;
      _xor(checksum, last);
      for (var i = 0; i < left; i++) {
        out[whole * 16 + i] = plain[whole * 16 + i] ^ pad[i];
      }
    }
    out.setAll(plain.length, _tag(checksum, offset, aad));
    return out;
  }

  /// Checks the tag before anything is returned.
  Uint8List decrypt(Uint8List sealed, Uint8List nonce, Uint8List aad) {
    if (sealed.length < tagLength) throw const PgpError('cut short');
    final n = sealed.length - tagLength;
    final out = Uint8List(n);
    final checksum = Uint8List(16);
    final offset = _startOffset(nonce);
    final block = Uint8List(16);
    final whole = n ~/ 16;
    for (var i = 0; i < whole; i++) {
      block.setRange(0, 16, sealed, i * 16);
      _xor(offset, _lAt(_ntz(i + 1)));
      _xor(block, offset);
      _dec.processBlock(block, 0, block, 0);
      _xor(block, offset);
      _xor(checksum, block);
      out.setRange(i * 16, i * 16 + 16, block);
    }
    final left = n - whole * 16;
    if (left > 0) {
      final pad = _lastPad(offset);
      final last = Uint8List(16);
      for (var i = 0; i < left; i++) {
        last[i] = out[whole * 16 + i] = sealed[whole * 16 + i] ^ pad[i];
      }
      last[left] = 0x80;
      _xor(checksum, last);
    }
    if (!sameBytes(_tag(checksum, offset, aad), Uint8List.sublistView(sealed, n))) {
      out.fillRange(0, n, 0);
      throw const PgpError('the data was changed');
    }
    return out;
  }

  Uint8List _lastPad(Uint8List offset) {
    _xor(offset, _lAsterisk);
    final pad = Uint8List(16);
    _enc.processBlock(offset, 0, pad, 0);
    return pad;
  }

  Uint8List _tag(Uint8List checksum, Uint8List offset, Uint8List aad) {
    _xor(checksum, offset);
    _xor(checksum, _lDollar);
    _enc.processBlock(checksum, 0, checksum, 0);
    _xor(checksum, _hash(aad));
    return checksum;
  }

  Uint8List _hash(Uint8List aad) {
    final sum = Uint8List(16);
    final offset = Uint8List(16);
    final block = Uint8List(16);
    final whole = aad.length ~/ 16;
    for (var i = 0; i < whole; i++) {
      _xor(offset, _lAt(_ntz(i + 1)));
      block.setRange(0, 16, aad, i * 16);
      _xor(block, offset);
      _enc.processBlock(block, 0, block, 0);
      _xor(sum, block);
    }
    final left = aad.length - whole * 16;
    if (left > 0) {
      _xor(offset, _lAsterisk);
      final last = Uint8List(16)..setRange(0, left, aad, whole * 16);
      last[left] = 0x80;
      _xor(last, offset);
      _enc.processBlock(last, 0, last, 0);
      _xor(sum, last);
    }
    return sum;
  }

  Uint8List _startOffset(Uint8List n) {
    if (n.isEmpty || n.length > 15) throw const PgpError('bad nonce');
    final nonce = Uint8List(16)..setAll(16 - n.length, n);
    // The first byte holds the tag length modulo 128 bits, which is zero for a 16-byte tag.
    nonce[15 - n.length] |= 1;
    final bottom = nonce[15] & 0x3F;
    nonce[15] &= 0xC0;
    final stretch = Uint8List(24);
    _enc.processBlock(nonce, 0, stretch, 0);
    for (var i = 0; i < 8; i++) {
      stretch[16 + i] = stretch[i] ^ stretch[i + 1];
    }
    final bits = bottom % 8;
    final bytes = bottom ~/ 8;
    final out = Uint8List(16);
    for (var i = 0; i < 16; i++) {
      out[i] = bits == 0 ? stretch[bytes + i]
        : ((stretch[bytes + i] << bits) | (stretch[bytes + i + 1] >> (8 - bits))) & 0xff;
    }
    return out;
  }

  Uint8List _lAt(int n) {
    while (n >= _l.length) {
      _l.add(_double(_l.last));
    }
    return _l[n];
  }

  static Uint8List _double(Uint8List block) {
    final out = Uint8List(16);
    var carry = 0;
    for (var i = 15; i >= 0; i--) {
      out[i] = ((block[i] << 1) | carry) & 0xff;
      carry = block[i] >> 7;
    }
    out[15] ^= 0x87 & -carry;
    return out;
  }

  static int _ntz(int n) => (n & -n).bitLength - 1;

  static void _xor(Uint8List a, Uint8List b) {
    for (var i = 0; i < 16; i++) {
      a[i] ^= b[i];
    }
  }
}
