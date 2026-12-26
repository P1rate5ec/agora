/// Making this phone one of the member's devices: new keys or a restored backup, and approving a new device from one
/// already in use. The server hands out a random number (challenge); every signed statement around it is written here,
/// so the server can never get a signature over text of its choosing.
library;

import 'dart:convert';
import 'dart:io';

import '../api/json_http.dart' show obj;
import '../auth/token_store.dart';
import 'api.dart';
import 'backup.dart';
import 'base.dart';
import 'models.dart';
import 'openpgp/keys.dart';
import 'openpgp/message.dart' show signStatement;
import 'sending.dart' show refusedWith;
import 'vault.dart';

final _nonce = RegExp(r'^[A-Za-z0-9_-]{43}$');

/// Asked before anything else: this is where Agora may insist on a fresh sign-in.
Future<Challenge> _challenge(SecureApi api, String purpose) async {
  final c = await api.challenge(purpose);
  if (!_nonce.hasMatch(c.nonce)) throw const SecureError('server', 'Agora sent something unexpected. Try again later.');
  return c;
}

Future<String> _prove(OwnKey k, List<String> parts) => signStatement(utf8Bytes(parts.join('|')), k);

Future<OwnDevice> _register(SecureApi api, String userId, OwnKey k, String name, Challenge ch) async {
  final dev = await api.register(key: k.publicArmored, name: name, challengeId: ch.id,
    proof: await _prove(k, ['agora-securemsg/register/v1', userId, suiteOpenPgp, k.fingerprint, ch.nonce]));
  if (dev.fingerprint != k.fingerprint) {
    throw const SecureError('server', 'Agora stored a different key than this phone made. Nothing was set up here.');
  }
  return dev;
}

Future<OwnDevice> approveDevice(SecureApi api, Vault v, ListedDevice target) async {
  final s = v.state, ch = await _challenge(api, 'approve');
  return api.approve(deviceId: target.deviceId, approver: s.deviceId, challengeId: ch.id, proof: await _prove(await v.me,
    ['agora-securemsg/approve/v1', s.userId, s.deviceId, s.fpr, target.deviceId, target.fingerprint, ch.nonce]));
}

Future<OwnDevice> startRecovery(SecureApi api, Vault v) async {
  final s = v.state, ch = await _challenge(api, 'recover');
  return api.recover(deviceId: s.deviceId, challengeId: ch.id,
    proof: await _prove(await v.me, ['agora-securemsg/recover/v1', s.userId, s.deviceId, s.fpr, ch.nonce]));
}

VaultState _freshState(String userId, OwnKey k, OwnDevice dev) {
  final s = VaultState(userId: userId, deviceId: dev.deviceId, deviceState: dev.state, created: DateTime.now().millisecondsSinceEpoch,
    privateKey: k.privateArmored, publicKey: k.publicArmored, fpr: k.fingerprint, namesKey: b64e(randomBytes(32)));
  _ownPin(s);
  return s;
}
void _ownPin(VaultState s) => s.contact(s.userId).pins
  ..removeWhere((p) => p.fpr == s.fpr)
  ..insert(0, Pin(fpr: s.fpr, deviceId: s.deviceId, openpgpKey: s.publicKey, firstSeen: s.created, state: PinState.trusted));

/// Saves on this phone. If that fails, takes the device just registered back off the account rather than leave a dead one.
Future<Vault> _save(SecureApi api, Directory dir, TokenStore keys, VaultState s, OwnDevice dev, {Future<void> Function(Vault)? fill}) async {
  try {
    return await Vault.create(dir, keys, s, fill: fill);
  } on Object {
    if (!dev.restored) {
      try {
        await api.revoke(s.deviceId);
      } on Object { /* the member can remove it from another device */ }
    }
    rethrow;
  }
}

Future<Vault> createDevice(SecureApi api, Directory dir, TokenStore keys, String userId, String name) async {
  final ch = await _challenge(api, 'register');
  final k = await OwnKey.generate();
  final dev = await _register(api, userId, k, name, ch);
  return _save(api, dir, keys, _freshState(userId, k, dev), dev);
}

/// Brings a full backup back. With its key still on the account this phone simply becomes that device again. If the
/// key was removed meanwhile, the messages and contacts come back under a new key, which then needs approving.
Future<({Vault vault, bool newKey})> restoreDevice(SecureApi api, Directory dir, TokenStore keys, String userId, String name, BackupData data) async {
  final old = data.state;
  var k = await OwnKey.read(old.privateKey);
  var newKey = false;
  OwnDevice dev;
  try {
    dev = await _register(api, userId, k, name, await _challenge(api, 'register'));
  } on Object catch (e) {
    if (!refusedWith(e, const {'key_removed', 'key_expired'})) rethrow;
    k = await OwnKey.generate();
    dev = await _register(api, userId, k, name, await _challenge(api, 'register'));
    newKey = true;
  }
  final json = {...obj(jsonDecode(jsonEncode(old.toJson()))), 'device_id': dev.deviceId, 'device_state': dev.state, 'fpr': k.fingerprint,
    'pgp': {'privateKey': k.privateArmored, 'publicKey': k.publicArmored}, 'created': DateTime.now().millisecondsSinceEpoch,
    'next_seq': 1, 'backup_at': newKey ? null : data.made};
  final s = VaultState.fromJson(json);
  if (newKey) {
    for (final p in s.contact(userId).pins) {
      if (p.fpr == old.fpr) p.state = PinState.retired;
    }
  }
  _ownPin(s);
  final now = DateTime.now().millisecondsSinceEpoch;
  final live = [for (final m in data.messages) if (m.expiresAt == null || m.expiresAt! > now) m];
  final vault = await _save(api, dir, keys, s, dev, fill: (v) async {
    for (var i = 0; i < live.length; i += 200) {
      await v.commit((_) => Changes(put: live.sublist(i, i + 200 > live.length ? live.length : i + 200)));
    }
    await v.commit((_) => Changes(seen: data.seen));
  });
  return (vault: vault, newKey: newKey);
}
