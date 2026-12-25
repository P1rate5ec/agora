/// AES key wrap (RFC 3394) over Pointy Castle's AES, checked against the RFC's test vectors.
library;

import 'dart:typed_data';

import 'package:pointycastle/export.dart' show AESEngine, KeyParameter;

import 'bytes.dart';

final _iv = Uint8List(8)..fillRange(0, 8, 0xA6);

Uint8List aesWrap(Uint8List kek, Uint8List key) {
  if (key.length < 16 || key.length % 8 != 0) throw const PgpError('bad key length');
  final aes = AESEngine()..init(true, KeyParameter(kek));
  final n = key.length ~/ 8;
  final r = Uint8List.fromList(key);
  final block = Uint8List(16)..setAll(0, _iv);
  for (var j = 0; j < 6; j++) {
    for (var i = 0; i < n; i++) {
      block.setRange(8, 16, r, i * 8);
      aes.processBlock(block, 0, block, 0);
      r.setRange(i * 8, i * 8 + 8, block, 8);
      _xorCount(block, n * j + i + 1);
    }
  }
  return cat([block.sublist(0, 8), r]);
}

Uint8List aesUnwrap(Uint8List kek, Uint8List wrapped) {
  if (wrapped.length < 24 || wrapped.length % 8 != 0) throw const PgpError('bad key length');
  final aes = AESEngine()..init(false, KeyParameter(kek));
  final n = wrapped.length ~/ 8 - 1;
  final r = Uint8List.fromList(wrapped.sublist(8));
  final block = Uint8List(16)..setRange(0, 8, wrapped);
  for (var j = 5; j >= 0; j--) {
    for (var i = n - 1; i >= 0; i--) {
      _xorCount(block, n * j + i + 1);
      block.setRange(8, 16, r, i * 8);
      aes.processBlock(block, 0, block, 0);
      r.setRange(i * 8, i * 8 + 8, block, 8);
    }
  }
  if (!sameBytes(block.sublist(0, 8), _iv)) throw const PgpError('wrong key');
  return r;
}

void _xorCount(Uint8List block, int t) {
  for (var k = 7; t > 0; k--, t >>= 8) {
    block[k] ^= t & 0xff;
  }
}
