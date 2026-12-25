/// Safety numbers, exactly as the web client builds them (lib/securemsg/safety.ts): for each person SHA-512 over
/// `agora-openpgp|fp|<user id>` and their device fingerprints in order, cut to 30 bytes; the two halves sorted and
/// printed as twelve groups of five digits. Both people see the same number. It changes when either adds or removes
/// a device.
library;

import 'dart:math' show min;
import 'dart:typed_data';

import 'package:crypto/crypto.dart' show sha512;

import 'base.dart';

int _compare(List<int> a, List<int> b) {
  for (var i = 0; i < min(a.length, b.length); i++) {
    if (a[i] != b[i]) return a[i] - b[i];
  }
  return a.length - b.length;
}

List<int> _half(String user, List<String> fingerprints) {
  var h = utf8Bytes('agora-openpgp|fp|$user') as List<int>;
  for (final f in [for (final x in fingerprints) unhex(x)]..sort(_compare)) {
    h = sha512.convert(cat([h, f])).bytes;
  }
  return sha512.convert(h).bytes.sublist(0, 30);
}

String safetyNumber(String userA, List<String> fingerprintsA, String userB, List<String> fingerprintsB) {
  final halves = [_half(userA, fingerprintsA), _half(userB, fingerprintsB)]..sort(_compare);
  return [for (final h in halves) for (var i = 0; i < 30; i += 5)
    (Uint8List.fromList(h.sublist(i, i + 5)).fold(0, (n, x) => (n << 8) | x) % 100000).toString().padLeft(5, '0')].join(' ');
}

/// "ABCD 1234 ...": groups of four, for reading a fingerprint aloud.
String groupedFingerprint(String fpr) =>
  [for (var i = 0; i < fpr.length; i += 4) fpr.substring(i, min(i + 4, fpr.length))].join(' ');
