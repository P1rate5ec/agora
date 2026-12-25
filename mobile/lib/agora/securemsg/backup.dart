/// A full backup, in the web client's file format, so either can read the other's: this device's keys, contacts (with
/// what was verified), conversations and messages, locked with its own passphrase (Argon2id, then AES-256-GCM).
/// Disappearing messages are left out on purpose. The marks of messages already seen come along, so an old message
/// cannot be shown as new after a restore.
library;

import 'dart:convert';
import 'dart:isolate';
import 'dart:typed_data';

import 'package:cryptography/cryptography.dart' show AesGcm, Mac, SecretBox, SecretBoxAuthenticationError, SecretKey;

import '../api/json_http.dart' show Json, integer, obj, objList, str;
import 'base.dart';
import 'kdf.dart';
import 'models.dart';
import 'openpgp/keys.dart' show OwnKey;
import 'vault.dart';

const _format = 'agora-securemsg-backup/1';
const maxBackupBytes = 200000000;

typedef BackupData = ({VaultState state, int made, List<StoredMessage> messages, Map<String, int> seen});

const _notBackup = SecureError('bad_backup', 'This is not an Agora secure-messages backup.');
const _damaged = SecureError('bad_backup', 'This backup is damaged or from a newer version of Agora.');

void needPassphrase(String p) {
  if (p.length < minPassphrase) throw const SecureError('weak_passphrase', 'Use a passphrase of at least $minPassphrase characters.');
}

Future<String> makeBackup(Vault vault, String passphrase, {KdfCost cost = kdfCost}) async {
  needPassphrase(passphrase);
  final state = VaultState.fromJson(obj(jsonDecode(jsonEncode(vault.state.toJson()))));
  for (final c in state.conversations.values) {
    if (c.preview?.expiresAt != null) c.preview = null;
  }
  final messages = [for (final m in await vault.allMessages()) if (m.expiresAt == null)
    (m.status == 'sending' ? m.delivered(status: 'failed', error: 'Not confirmed before the backup.') : m).toJson(withWire: false)];
  final data = {'user_id': state.userId, 'made': DateTime.now().millisecondsSinceEpoch, 'state': state.toJson(), 'messages': messages,
    'seen': [for (final e in vault.allSeen().entries) {'id': e.key, 'at': e.value}]};
  final kdf = newKdf(cost), nonce = randomBytes(12);
  final key = await passphraseKey(passphrase, kdf);
  final ct = await Isolate.run(() async => (await AesGcm.with256bits().encrypt(utf8Bytes(jsonEncode(data)), secretKey: SecretKey(key),
    nonce: nonce, aad: utf8Bytes(_format))).concatenation(nonce: false));
  return jsonEncode({'format': _format, 'kdf': kdf, 'iv': b64e(nonce), 'ct': b64e(ct)});
}

/// Opens a backup file of [userId]. Only keys made in Agora are taken: a key brought from another OpenPGP program, or
/// the web client's other kind of encryption, stays on the web.
Future<BackupData> openBackup(String text, String passphrase, String userId) async {
  final Json f;
  final Uint8List nonce, ct;
  try {
    f = obj(jsonDecode(text));
    if (f['format'] != _format || !kdfOk(f['kdf'])) throw _notBackup;
    nonce = b64d(f['iv']);
    ct = b64d(f['ct']);
    if (nonce.length != 12 || ct.length < 16) throw _notBackup;
  } on FormatException {
    throw _notBackup;
  } on BadMessage {
    throw _notBackup;
  }
  final key = await passphraseKey(passphrase, obj(f['kdf']));
  final Object? data;
  try {
    data = await Isolate.run(() async => jsonDecode(utf8.decode(await AesGcm.with256bits().decrypt(
      SecretBox(Uint8List.sublistView(ct, 0, ct.length - 16), nonce: nonce, mac: Mac(ct.sublist(ct.length - 16))),
      secretKey: SecretKey(key), aad: utf8Bytes(_format)))));
  } on SecretBoxAuthenticationError {
    throw const SecureError('wrong_passphrase', "That is not this backup's passphrase, or the file is damaged.");
  } on FormatException {
    throw _damaged;
  }
  final d = obj(data), state = obj(d['state']);
  if (state['v'] != 2 || d['messages'] is! List || d['seen'] is! List) throw _damaged;
  if (d['user_id'] != userId || state['user_id'] != userId) {
    throw const SecureError('bad_backup', 'This backup belongs to another Agora account. Sign in to that account to restore it.');
  }
  if (state['mode'] != suiteOpenPgp) {
    throw const SecureError('bad_backup', 'This backup uses a kind of encryption the phone app does not have. Restore it on the web.');
  }
  final VaultState s;
  final List<StoredMessage> messages;
  try {
    s = VaultState.fromJson(state);
    messages = [for (final m in objList(d['messages'])) StoredMessage.fromJson(m)];
  } on TypeError {
    throw _damaged;
  }
  try {
    final k = await OwnKey.read(s.privateKey);
    if (k.fingerprint != s.fpr || b64d(s.namesKey).length != 32) throw _damaged;
  } on PgpError {
    throw const SecureError('bad_backup', 'This backup holds a key from another OpenPGP program, which the phone app cannot use. '
      'Restore it on the web, or set up this phone with new keys and approve it from there.');
  } on BadMessage {
    throw _damaged;
  }
  return (state: s, made: integer(d['made']), messages: messages, seen: {for (final x in objList(d['seen'])) str(x['id']): integer(x['at'])});
}
