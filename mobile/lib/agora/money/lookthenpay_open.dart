import 'dart:convert';
import 'dart:isolate';
import 'dart:typed_data';

import 'package:crypto/crypto.dart' as hash;
import 'package:cryptography/cryptography.dart';

/// The download did not open, or is not the file that was checked. [toString] is the sentence for the member.
class WrongFile implements Exception {
  const WrongFile(this.text);

  final String text;

  @override
  String toString() => text;
}

const _nonce = 12, _tag = 16;

/// Larger files are for a computer: the phone has to hold the file in its memory twice to open it.
const maxOnPhone = 50 * 1024 * 1024;

/// Opens the encrypted file a buyer downloaded (12-byte nonce, then AES-256-GCM output with its tag) and proves that it
/// is the file the claims were checked on. Works on this phone; the key and the file are sent nowhere.
Future<Uint8List> openPackage(Uint8List bytes, String keyB64, String sha256) async {
  final Uint8List plain;
  try {
    if (bytes.length < _nonce + _tag) throw const FormatException();
    plain = await _decrypt(bytes, base64Decode(keyB64));
  } catch (_) {
    throw const WrongFile('The download did not open. It may have been cut off: try again.');
  }
  if ('${hash.sha256.convert(plain)}' != sha256.toLowerCase()) {
    throw const WrongFile('This is not the file that was checked. Do not use it, and write to support from the Help page.');
  }
  return plain;
}

Future<Uint8List> _decrypt(Uint8List bytes, List<int> key) async {
  final box = SecretBox(Uint8List.sublistView(bytes, _nonce, bytes.length - _tag),
    nonce: Uint8List.sublistView(bytes, 0, _nonce), mac: Mac(Uint8List.sublistView(bytes, bytes.length - _tag)));
  return Uint8List.fromList(await AesGcm.with256bits().decrypt(box, secretKey: SecretKey(key)));
}

/// [openPackage] away from the screen's own thread, which must not freeze. Replaced in tests, where time stands still.
Future<Uint8List> Function(Uint8List bytes, String keyB64, String sha256) openInBackground =
  (bytes, keyB64, sha256) => Isolate.run(() => openPackage(bytes, keyB64, sha256));

/// A file name that is safe to save: no folders, no control characters.
String safeFileName(String name) {
  final clean = name.replaceAll(RegExp(r'[\\/:*?"<>|\u0000-\u001f]'), '_').replaceFirst(RegExp(r'^\.+'), '').trim();
  return clean.isEmpty ? 'agora-file' : clean;
}
