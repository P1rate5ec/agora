/// Vault content on this phone: titles, notes and files, the sealed-value check, and proof files. The same rules as
/// the web client (web/src/lib/vault/entries.ts). Everything here works on decrypted content in memory; nothing in
/// this file talks to the server.
library;

import 'dart:convert';
import 'dart:typed_data';

import 'package:crypto/crypto.dart' show sha256;

import '../api/json_http.dart' show Json;
import 'vault_api.dart';
import 'vault_crypto.dart';
import 'vault_problem.dart';

class VaultFileInfo {
  const VaultFileInfo({required this.name, this.type = '', this.size = 0});

  final String name;
  final String type;
  final int size;

  Json toJson() => {'name': name, 'type': type, 'size': size};
}

/// The encrypted details of an entry, once opened.
class VaultMeta {
  const VaultMeta({this.title = '', this.file, this.salt});

  final String title;

  /// Set when the content is a file rather than a note.
  final VaultFileInfo? file;
  final Uint8List? salt;
}

class OpenedContent {
  const OpenedContent({required this.meta, required this.bytes, required this.matchesSeal});

  final VaultMeta meta;
  final Uint8List bytes;

  /// Does the decrypted content fit the value that was time-stamped? False: it was changed after sealing.
  final bool matchesSeal;
}

String _cut(String s, int max) => s.length > max ? s.substring(0, max) : s;

/// Half of a surrogate pair cannot be drawn; it becomes the replacement character.
String _drawable(String s) => utf8.decode(utf8.encode(s), allowMalformed: true);

/// The details come from whoever made the entry, so every field is checked before it is shown or used as a file name.
VaultMeta readMeta(Map<String, Object?>? meta) {
  final f = meta?['file'];
  return VaultMeta(
    title: meta?['title'] is String ? _drawable(_cut(meta!['title'] as String, 300)) : '',
    file: f is Map && f['name'] is String
      ? VaultFileInfo(name: safeFileName(f['name'] as String),
          type: f['type'] is String ? _cut(f['type'] as String, 100) : '',
          size: f['size'] is num && (f['size'] as num).isFinite ? (f['size'] as num).toInt() : 0)
      : null,
    salt: commitSaltOf(meta));
}

final _unsafeInName = RegExp('[\\u0000-\\u001f\\u007f-\\u009f\\u200b-\\u200f\\u202a-\\u202e\\u2066-\\u2069\\\\/:*?"<>|]');

/// No folders, control or direction-changing characters (they can disguise "report.exe" as a document).
String safeFileName(String name) {
  final s = name.replaceAll(_unsafeInName, '').replaceFirst(RegExp(r'^\.+'), '').trim();
  return s.isEmpty ? 'file' : _drawable(_cut(s, 120));
}

/// Opens [c] with its entry [key]. A wrong key or damaged content throws.
Future<OpenedContent> openContent(SealedContent c, List<int> key) => vaultWork(c.ciphertext.length, () async {
  final bytes = await decryptEntry(c.ciphertext, c.nonce, key);
  final meta = readMeta(await decryptMeta(c.encryptedMeta, key));
  return OpenedContent(meta: meta, bytes: bytes,
    matchesSeal: await verifyCommitment(c.sha256, bytes, meta.salt, alg: c.commitAlg));
});

enum VaultPreview { text, picture, none }

/// Not SVG: it can carry script (the web client refuses it too).
const _pictures = {'image/png', 'image/jpeg', 'image/gif', 'image/webp'};
final _textTypes = RegExp(r'^text/|^application/json$');
final _textNames = RegExp(r'\.(txt|md|csv|tsv|json|tex|bib|py|r|jl|m)$', caseSensitive: false);

/// How a file can be shown; [bytes] null asks by type alone (before the content is loaded).
VaultPreview previewOf(VaultFileInfo? file, [Uint8List? bytes]) {
  if (file == null) return VaultPreview.text;
  if (_pictures.contains(file.type)) return VaultPreview.picture;
  if (!_textTypes.hasMatch(file.type) && !_textNames.hasMatch(file.name)) return VaultPreview.none;
  if (bytes == null) return VaultPreview.text;
  try {
    return utf8.decode(bytes).contains('\u0000') ? VaultPreview.none : VaultPreview.text;
  } on FormatException {
    return VaultPreview.none;
  }
}

String contentText(OpenedContent c) => utf8.decode(c.bytes, allowMalformed: true);

/// File name for saving opened content: the file's own name, or the note's title.
String saveName(VaultMeta m) {
  final file = m.file;
  if (file != null) return file.name;
  final title = _cut((m.title.isEmpty ? 'note' : m.title)
    .replaceAll(RegExp(r'[^\p{L}\p{N} _-]', unicode: true), '').trim(), 60);
  return '${title.isEmpty ? 'note' : _drawable(title)}.txt';
}

/// The short code tiled over a shared copy; the owner sees the same one beside the share, to tell copies apart.
String markCode(String watermarkId) =>
  watermarkId.substring(watermarkId.length > 8 ? watermarkId.length - 8 : 0).toUpperCase();

String formatSize(int n) {
  if (n < 1000) return '$n bytes';
  return n < 1000000 ? '${(n / 1000).round()} KB' : '${(n / 1000000).toStringAsFixed(1)} MB';
}

// ---------------------------------------------------------------- proof files

const _proofFormat = 'agora-vault-proof/v1';
const _proofAbout = 'To prove you had this content at that time, show this file together with the exact original content. '
  'Whoever has this file can check a guess of the content against it, so keep it private until you want to prove something.';

/// What the server's seal says, plus the entry's secret salt: without the salt nobody can check the content later.
/// The same bytes as the web client writes for the same entry.
String makeProof({required String sha256, required String commitAlg, required List<int>? salt, required Json seal}) =>
  const JsonEncoder.withIndent('  ').convert({'format': _proofFormat, 'about': _proofAbout, 'seal': seal,
    'value': {'alg': commitAlg, 'sha256': sha256, 'salt': salt == null ? null : b64(salt)}});

class ProofResult {
  const ProofResult({required this.content, required this.stamp, this.ref});

  /// The content is the one the proof was made for.
  final bool content;

  /// The time record in the file fits the value and itself. Not that it is true: anybody can write such a file for any
  /// date.
  final bool stamp;

  /// What to ask Agora's record about ([VaultClient.checkStamp]), the only thing that vouches for the date.
  final Json? ref;
}

/// Checks [content] against a proof file, here on the phone: does it belong to this content, and does it fit itself?
Future<ProofResult> checkProof(String proofText, List<int> content) async {
  Object? p;
  try {
    p = jsonDecode(proofText);
  } on FormatException {
    throw const VaultProblem('That is not a proof file.');
  }
  final value = p is Map ? p['value'] : null;
  final seal = p is Map ? p['seal'] : null;
  final want = value is Map ? value['sha256'] : null;
  if (p is! Map || p['format'] != _proofFormat || value is! Map || want is! String || seal is! Map) {
    throw const VaultProblem('That is not a vault proof file.');
  }
  final salt = commitSaltOf({'commit_salt': value['salt']});
  final proofs = [if (seal['proofs'] case final List<Object?> l) for (final x in l) if (x is Map) x];
  final chain = proofs.where((x) => x['method'] == 'local_chain').firstOrNull?['data'];
  final d = chain is Map ? chain : const <Object?, Object?>{};
  final line = ['agora-seal-chain/v1', for (final k in const ['seq', 'prev_hash', 'sha256', 'seal_id', 'at']) '${d[k] ?? ''}']
    .join('|');
  final stamp = d['sha256'] == want && d['entry_hash'] == sha256.convert(utf8.encode(line)).toString();
  final alg = value['alg'] == commitV2 ? commitV2 : commitLegacy;
  return ProofResult(
    content: await vaultWork(content.length, () => verifyCommitment(want, content, salt, alg: alg)),
    stamp: stamp,
    ref: stamp ? {for (final k in const ['seal_id', 'sha256', 'at', 'entry_hash']) k: '${d[k] ?? ''}'} : null);
}
