/// Fingerprints and seal proof files, on the phone. A Dart copy of web/src/lib/evidence/{proof,fingerprint}.ts and of
/// services/agora/modules/seal/verify.py: files are hashed and blinded here and never uploaded to be hashed.
/// Cross-checked byte for byte in test/agora/ip_proof_test.dart.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:crypto/crypto.dart' as hashes;
import 'package:cryptography/cryptography.dart' as sig;

import '../api/json_http.dart';

const plainAlg = 'sha256';
const blindedAlg = 'hmac-sha256-salted/v1';
final _hex64 = RegExp(r'^[0-9a-f]{64}$');

bool isHex64(Object? v) => v is String && _hex64.hasMatch(v);

String hexOf(List<int> bytes) => [for (final b in bytes) b.toRadixString(16).padLeft(2, '0')].join();

List<int>? _unhex(String s) {
  if (s.length.isOdd || !RegExp(r'^[0-9a-fA-F]*$').hasMatch(s)) return null;
  return [for (var i = 0; i < s.length; i += 2) int.parse(s.substring(i, i + 2), radix: 16)];
}

/// SHA-256 of a stream of pieces (a file of any size never sits in memory). [onBytes] gets the running total.
Future<String> sha256OfStream(Stream<List<int>> stream, {void Function(int done)? onBytes}) async {
  final out = _Digest();
  final input = hashes.sha256.startChunkedConversion(out);
  var done = 0;
  await for (final part in stream) {
    input.add(part);
    done += part.length;
    onBytes?.call(done);
  }
  input.close();
  return out.value.toString();
}

class _Digest implements Sink<hashes.Digest> {
  late hashes.Digest value;
  @override
  void add(hashes.Digest data) => value = data;
  @override
  void close() {}
}

String textSha256(String text) => hashes.sha256.convert(utf8.encode(text)).toString();

/// A fresh secret code (32 random bytes, hex).
String newCode([Random? random]) {
  final r = random ?? Random.secure();
  return hexOf([for (var i = 0; i < 32; i++) r.nextInt(256)]);
}

/// The value that is sealed for a file fingerprint and a secret code.
String blind(String fileSha256, String code) => hashes.Hmac(hashes.sha256, _unhex(code)!)
  .convert([...utf8.encode('agora-seal/v2|commit|'), ..._unhex(fileSha256)!]).toString();

/// One seal proof, as downloaded.
class ProofFile {
  ProofFile(this.json);
  final Json json;

  String get sha256 => str(json['sha256']);
  String get sealedAt => str(json['sealed_at']);
  String get commitAlg => str(obj(json['blinding'])['commit_alg'], plainAlg);
  String get salt => str(obj(json['blinding'])['salt']);
  List<Json> get proofs => objList(json['proofs']);
}

bool _isProof(Object? p) => p is Map && p['format'] == 'agora-seal-proof/v1' && isHex64(p['sha256']) && p['proofs'] is List;

/// The proofs in a downloaded file: a seal's proof, a record with the proofs of all its versions, or a timeline.
/// Throws a [FormatException] whose message is a sentence a member can act on.
List<ProofFile> readProofs(String text) {
  Object? raw;
  try {
    raw = jsonDecode(text);
  } on FormatException {
    throw const FormatException('This is not a proof file. Choose the .json file you downloaded from Agora.');
  }
  final x = obj(raw);
  final earlier = x['earlier_proofs'];
  final many = x['proofs'];
  final found = <Object?>[
    raw, x['proof'],
    if (earlier is List) for (final e in earlier) obj(e)['proof'],
    if (many is Map) ...many.values,
  ].where(_isProof).map((p) => ProofFile(obj(p))).toList();
  if (found.isEmpty) throw const FormatException('This file is not an Agora proof, or it is damaged.');
  return found;
}

enum CheckState { ok, bad, unknown }

class ProofCheck {
  const ProofCheck(this.id, this.state, this.text);
  /// file | entry | signature | outside
  final String id;
  final CheckState state;
  final String text;
}

class ProofResult {
  const ProofResult(this.verdict, this.checks, this.sealedAt);
  final CheckState verdict;
  final List<ProofCheck> checks;
  final String sealedAt;
}

bool _same(Object? a, Object? b) => a is String && b is String && a.toLowerCase() == b.toLowerCase();

ProofCheck _fileCheck(ProofFile p, String? file, String code) {
  if (file == null) return const ProofCheck('file', CheckState.unknown, 'No file chosen, so nothing was compared with the proof.');
  if (p.commitAlg == plainAlg) {
    return _same(file, p.sha256) ? const ProofCheck('file', CheckState.ok, 'This is exactly the file that was sealed.')
      : const ProofCheck('file', CheckState.bad,
          'This is not the file that was sealed. Even one changed character makes a different file.');
  }
  if (p.commitAlg != blindedAlg) return const ProofCheck('file', CheckState.unknown, 'This proof uses a method this app does not know.');
  final salt = (p.salt.isEmpty ? code : p.salt).trim().toLowerCase();
  if (!isHex64(salt)) {
    return const ProofCheck('file', CheckState.unknown, "This seal is private: the owner's secret code is needed to compare a file with it.");
  }
  return _same(blind(file, salt), p.sha256) ? const ProofCheck('file', CheckState.ok, 'This is exactly the file that was sealed.')
    : const ProofCheck('file', CheckState.bad, 'The file or the secret code does not match the seal.');
}

/// The chain entry, recomputed; null when the time or the seal in the file was changed.
String? _entryHash(ProofFile p) {
  final found = p.proofs.where((x) => x['method'] == 'local_chain');
  if (found.isEmpty) return null;
  final d = obj(found.first['data']);
  if (!_same(d['sha256'], p.sha256)) return null;
  final hash = textSha256('agora-seal-chain/v1|${d['seq']}|${d['prev_hash']}|${d['sha256']}|${d['seal_id']}|${d['at']}');
  return _same(hash, d['entry_hash']) && d['at'] == p.json['sealed_at'] ? hash : null;
}

Future<ProofCheck> _signatureCheck(ProofFile p, String? entry, List<String>? keys) async {
  if (p.json['signature'] is! Map) return const ProofCheck('signature', CheckState.unknown, 'The file carries no signature from Agora.');
  final s = obj(p.json['signature']);
  var good = false;
  final key = _unhex(str(s['public_key'])), signature = _unhex(str(s['signature']));
  if (entry != null && key?.length == 32 && signature?.length == 64) {
    try {
      good = await sig.Ed25519().verify(utf8.encode('agora-seal-signature/v1|$entry'),
        signature: sig.Signature(signature!, publicKey: sig.SimplePublicKey(key!, type: sig.KeyPairType.ed25519)));
    } catch (_) {
      good = false;
    }
  }
  if (!good) {
    return const ProofCheck('signature', CheckState.bad, 'The signature is not valid, so this file was changed or did not come from Agora.');
  }
  if (keys == null) {
    return const ProofCheck('signature', CheckState.unknown,
      "The signature fits the key inside the file, but Agora's published keys could not be loaded to compare.");
  }
  return keys.any((k) => _same(k, s['public_key'])) ? const ProofCheck('signature', CheckState.ok, 'Signed by Agora.')
    : const ProofCheck('signature', CheckState.bad, "The file is signed with a key that is not Agora's.");
}

ProofCheck _outsideCheck(ProofFile p) {
  final ext = p.proofs.where((x) => x['method'] != 'local_chain').toList();
  const id = 'outside';
  if (p.json['sandbox'] == true || ext.any((x) => obj(x['data'])['sandbox'] == true)) {
    return const ProofCheck(id, CheckState.unknown, 'The outside timestamp in this file is a test and proves nothing.');
  }
  if (ext.any((x) => x['status'] == 'complete')) {
    return const ProofCheck(id, CheckState.unknown,
      'An outside timestamp is included. This app does not check it; an expert can, with the instructions in the file.');
  }
  return ProofCheck(id, CheckState.unknown, ext.isEmpty ? "No outside timestamp: the time rests on Agora's own log."
    : 'An outside timestamp was asked for and is not finished yet.');
}

/// Everything is computed here. [keys] are Agora's published keys, null when they could not be loaded (offline).
Future<ProofResult> checkProof(ProofFile p, String? fileSha256, List<String>? keys, [String code = '']) async {
  final entry = _entryHash(p);
  final checks = [
    _fileCheck(p, fileSha256, code),
    entry != null ? const ProofCheck('entry', CheckState.ok, 'The time and the seal fit together; neither was changed.')
      : const ProofCheck('entry', CheckState.bad, 'The time or the seal in this file was changed.'),
    await _signatureCheck(p, entry, keys),
    _outsideCheck(p),
  ];
  final main = checks.where((c) => c.id != 'outside');
  final verdict = main.any((c) => c.state == CheckState.bad) ? CheckState.bad
    : main.every((c) => c.state == CheckState.ok) ? CheckState.ok : CheckState.unknown;
  return ProofResult(verdict, checks, p.sealedAt);
}

/// Checks against each proof in a file and returns the one that fits; the first one when none does.
Future<ProofResult> checkProofs(List<ProofFile> list, String? fileSha256, List<String>? keys, [String code = '']) async {
  final all = [for (final p in list) await checkProof(p, fileSha256, keys, code)];
  return all.firstWhere((r) => r.checks.first.state == CheckState.ok, orElse: () => all.first);
}

String sizeLabel(int bytes) {
  if (bytes < 1000) return '$bytes bytes';
  const units = ['kB', 'MB', 'GB', 'TB'];
  var n = bytes / 1000;
  var i = 0;
  while (n >= 1000 && i < units.length - 1) {
    n /= 1000;
    i++;
  }
  return '${n < 10 ? n.toStringAsFixed(1) : n.round()} ${units[i]}';
}

String fileName(String title, String suffix) {
  var t = title.trim().replaceAll(RegExp(r'[^\p{L}\p{N}]+', unicode: true), '-').replaceAll(RegExp(r'^-|-$'), '');
  if (t.length > 60) t = t.substring(0, 60);
  return '${t.isEmpty ? 'agora' : t}$suffix';
}
