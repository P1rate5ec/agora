import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/auth/device_wipe.dart';
import 'package:zulip/agora/auth/token_store.dart';
import 'package:zulip/agora/services.dart';
import 'package:zulip/agora/theme.dart';
import 'package:zulip/agora/vault/vault_content.dart';
import 'package:zulip/agora/vault/vault_crypto.dart';
import 'package:zulip/agora/vault/vault_files.dart';
import 'package:zulip/agora/vault/vault_fingerprint.dart';
import 'package:zulip/agora/vault/vault_keys.dart';
import 'package:zulip/agora/vault/vault_recovery.dart';

import 'fake_http.dart';

const when = '2026-12-20T10:00:00+00:00';
const later = '2027-01-02T10:00:00+00:00';

http.Response answer(int status, Object body) =>
  http.Response(jsonEncode(body), status, headers: {'content-type': 'application/json'});

/// The phone's file screens: hands out [next], keeps what was saved.
class FakeFiles extends VaultFiles {
  PickedVaultFile? next;
  final Map<String, Uint8List> saved = {};

  void give(String name, List<int> bytes, {String type = '', int? size}) => next = PickedVaultFile(name: name, type: type,
    size: size ?? bytes.length, read: () async => Uint8List.fromList(bytes));

  /// How often the copies left behind were cleared.
  int cleared = 0;

  @override
  Future<void> clear() async => cleared++;

  @override
  Future<PickedVaultFile?> pick() async => next;

  @override
  Future<bool> save(String name, Uint8List bytes) async {
    saved[name] = bytes;
    return true;
  }
}

/// A small vault server: remembers keys, entries, shares and recovery, with the server's own rules where a screen
/// depends on them (409 for another key, 410 for a stopped share, the acknowledgement after a key change).
class VaultServer {
  VaultServer() {
    VaultFiles.instance = files;
    addTearDown(() => VaultFiles.instance = const VaultFiles());
    fake
      ..on('GET /v1/account/me', {'user_id': 'u1', 'display_name': 'Ada', 'age_checked': true})
      ..on('GET /v1/requests/connections', [
        for (final n in names.entries) {'user_id': n.key, 'display_name': n.value, 'conversation_id': null}])
      ..on('GET /v1/vault/limits', {'max_content_bytes': maxBytes, 'max_share_days': 90})
      ..routes['PUT /v1/vault/keys/me'] = _putKey
      ..routes['GET /v1/vault/keys/me/history'] = ((_) => history)
      ..routes['GET /v1/vault/entries'] = _list
      ..routes['POST /v1/vault/entries'] = ((r) {
        final e = {'id': 'v${entries.length + 1}', ..._body(r), 'created_at': when, 'timestamp': stamp ? _stamp : null};
        _entry(e);
        return {...e}..remove('ciphertext');
      })
      ..routes['GET /v1/vault/shared-with-me'] = ((_) => sharedWithMe)
      ..routes['GET /v1/vault/keys/me/backup'] = ((_) => backup ?? answer(404, {'detail': 'no backup'}))
      ..routes['PUT /v1/vault/keys/me/backup'] = _putBackup
      ..routes['DELETE /v1/vault/keys/me/backup/previous'] = ((_) { backup = {...backup!, 'previous': <Object>[]}; return {'deleted': true}; })
      ..routes['POST /v1/vault/proofs/check'] = ((r) => record ?? answer(503, {'detail': 'down'}))
      ..routes['DELETE /v1/vault/keys/me/backup'] = ((_) { backup = null; return {'deleted': true}; })
      ..routes['GET /v1/vault/recovery/contacts'] = ((_) => contacts)
      ..routes['PUT /v1/vault/recovery/contacts'] = ((r) => _contactSet(_body(r)))
      ..on('DELETE /v1/vault/recovery/contacts', {'deleted': true})
      ..routes['GET /v1/vault/recovery/held'] = ((_) => held)
      ..routes['GET /v1/vault/recovery/requests/incoming'] = ((_) => incoming)
      ..routes['GET /v1/vault/recovery/requests/mine'] = ((_) => request)
      ..routes['POST /v1/vault/recovery/requests'] = ((r) => request = requestOf(_body(r)['temp_public_key'] as String));
    for (final id in names.keys) {
      fake.routes['GET /v1/vault/keys/$id/fingerprint'] = (_) => contactKeys[id] ?? answer(404, {'detail': 'no vault key'});
      fake.routes['POST /v1/vault/keys/$id/verify'] = (r) => contactKeys[id] = {...contactKeys[id]!,
        'verified_fingerprint': _body(r)['fingerprint'], 'verified_at': when, 'status': 'verified'};
      fake.routes['DELETE /v1/vault/keys/$id/verify'] = (_) {
        contactKeys[id] = {...contactKeys[id]!, 'verified_fingerprint': null, 'status': 'unverified'};
        return {'verified': false};
      };
    }
  }

  final FakeBackend fake = FakeBackend();
  final MemoryTokenStore store = MemoryTokenStore()..values[deviceOwnerKey] = 'u1';
  final FakeFiles files = FakeFiles();
  static const names = {'u2': 'Bob Reyes', 'u3': 'Cy Okoro', 'u4': 'Di Wu'};
  int maxBytes = 749800;
  bool stamp = true;
  String? key;
  String? keyChangedAt;
  List<Object> history = [];
  final List<Map<String, Object?>> entries = [];
  List<Object> sharedWithMe = [];
  Map<String, Object?>? backup;

  /// The answer about a proof file; null: Agora cannot be reached.
  Map<String, Object?>? record;
  Map<String, Object?> contacts = {'threshold': null, 'contacts': <Object>[], 'matches_backup': false};
  List<Object> held = [];
  List<Object> incoming = [];
  Map<String, Object?>? request;
  final Map<String, Map<String, Object?>> contactKeys = {};
  final Map<String, List<Map<String, Object?>>> shares = {};

  late final AgoraServices services = fake.services(store: store);
  late final VaultKeys keys = VaultKeys(store, services.features);

  static const _stamp = {'at': when, 'methods': {'local_chain': 'complete', 'opentimestamps': 'pending'}};

  static Map<String, Object?> _body(http.Request r) => (jsonDecode(r.body) as Map).cast<String, Object?>();

  Object? _putKey(http.Request r) {
    final body = _body(r);
    final now = key;
    if (now != null && now != body['public_key']) {
      final fp = vaultFingerprint(now);
      if (body['expected_fingerprint'] != fp) {
        return answer(409, {'detail': {'code': 'key_exists', 'message': 'exists', 'current_fingerprint': fp}});
      }
      keyChangedAt = when;
    }
    key = body['public_key'] as String;
    return {'public_key': key, 'changed_at': keyChangedAt, 'replaced': now != null && now != key};
  }

  Object? _putBackup(http.Request r) {
    final b = _body(r), old = backup;
    if (old != null && ['ciphertext', 'nonce', 'key_check'].every((k) => old[k] == b[k])) return old; // sent twice
    if (old != null && b['expected_key_check'] != old['key_check']) return answer(409, {'detail': 'another backup'});
    return backup = {...b, 'created_at': when, 'updated_at': when, 'can_change': true, 'previous': [
      if (old != null && old['key_fingerprint'] != b['key_fingerprint']) {...old, 'replaced_at': when}]};
  }

  Object? _list(http.Request r) {
    final offset = int.parse(r.url.queryParameters['offset'] ?? '0');
    return [for (final e in entries.reversed.skip(offset).take(50)) {...e}..remove('ciphertext')..remove('nonce')];
  }

  void _entry(Map<String, Object?> e) {
    final id = e['id'] as String;
    entries.add(e);
    fake
      ..routes['GET /v1/vault/entries/$id'] = ((_) => e)
      ..routes['DELETE /v1/vault/entries/$id'] = ((_) { entries.remove(e); return {'deleted': true}; })
      ..routes['PUT /v1/vault/entries/$id/owner-key'] = ((r) {
        e['owner_wrapped_key'] = _body(r)['owner_wrapped_key'];
        return e;
      })
      ..on('GET /v1/vault/entries/$id/proof', {'seal_id': 's1', 'sha256': e['sha256'], 'proofs': <Object>[]})
      ..on('GET /v1/vault/entries/$id/access-log', [
        {'user_id': 'u2', 'name': 'Bob Reyes', 'action': 'view', 'at': when},
        {'user_id': 'u3', 'name': null, 'action': 'denied_revoked', 'at': when}])
      ..routes['GET /v1/vault/entries/$id/shares'] = ((_) => shares[id] ?? <Object>[])
      ..routes['POST /v1/vault/entries/$id/shares'] = (r) {
        final b = _body(r);
        final to = b['recipient_id'] as String;
        final k = contactKeys[to]!;
        if (b['recipient_fingerprint'] != vaultFingerprint(k['public_key'] as String)
            || (k['recently_changed'] == true && b['acknowledge_key_change'] != true)) {
          return answer(409, {'detail': "the recipient's vault key changed recently"});
        }
        final s = {'id': 'sh1', 'entry_id': id, 'owner_id': 'u1', 'recipient_id': to, 'recipient_name': names[to],
          'expires_at': later, 'revoked_at': null, 'state': 'active', 'views': 0, 'watermark_id': 'wm_00001234abcd',
          'recipient_key_changed': false};
        shares[id] = [s];
        fake.routes['POST /v1/vault/shares/sh1/revoke'] = (_) => s..['state'] = 'revoked'..['revoked_at'] = when;
        return s;
      };
  }

  /// This phone's key, registered; and optionally entries.
  Future<VaultIdentity> withKey(int n) async {
    final id = await VaultIdentity.fromSeed(List.filled(32, n));
    await keys.adopt(id);
    key = id.publicKeyB64;
    return id;
  }

  Future<List<int>> addEntry(VaultIdentity me, String text, {String? title, VaultFileInfo? file, List<int>? bytes}) async {
    final enc = await encryptEntry(bytes ?? utf8.encode(text), me.publicKeyB64, title: title,
      kind: file == null ? 'idea' : 'file', meta: file == null ? null : {'file': file.toJson()});
    _entry({'id': 'v${entries.length + 1}', ...enc.body, 'created_at': when, 'timestamp': _stamp, 'active_shares': 0});
    return enc.entryKey;
  }

  /// [from] shares something with this phone's key [to].
  Future<void> addShared(VaultIdentity to, String text, {VaultFileInfo? file, String id = 'in1'}) async {
    final enc = await encryptEntry(utf8.encode(text), to.publicKeyB64, title: 'From Bob', meta: file == null ? null
      : {'file': file.toJson()});
    sharedWithMe = [...sharedWithMe, {'id': id, 'owner_id': 'u2', 'owner_name': 'Bob Reyes', 'recipient_id': 'u1',
      'expires_at': later, 'state': 'active', 'watermark_id': 'wm_0000feedbeef', 'recipient_key_changed': false}];
    fake.on('GET /v1/vault/shares/$id/content', {...enc.body, 'wrapped_key': enc.body['owner_wrapped_key'], 'share_id': id,
      'watermark_id': 'wm_0000feedbeef', 'expires_at': later});
  }

  void contactKey(String id, VaultIdentity k, {bool recent = false, String? verified}) {
    final fp = vaultFingerprint(k.publicKeyB64);
    contactKeys[id] = {'user_id': id, 'public_key': k.publicKeyB64, 'fingerprint': fp, 'recently_changed': recent,
      'changed_at': recent ? when : null, 'verified_fingerprint': verified, 'verified_at': verified == null ? null : when,
      'status': verified == null ? 'unverified' : verified == fp ? 'verified' : 'changed'};
  }

  Object _contactSet(Map<String, Object?> b) {
    for (final s in (b['shares'] as List).cast<Map<String, Object?>>()) {
      final k = contactKeys[s['contact_id']]!;
      if (s['recipient_fingerprint'] != vaultFingerprint(k['public_key'] as String)
          || (k['recently_changed'] == true && s['acknowledge_key_change'] != true)) {
        return answer(409, {'detail': "the recipient's vault key changed recently"});
      }
    }
    return contacts = _saved(b);
  }

  Map<String, Object?> _saved(Map<String, Object?> b) => {'threshold': b['threshold'], 'matches_backup': true,
    'contacts': [for (final s in b['shares'] as List) {'contact_id': (s as Map)['contact_id'],
      'display_name': names[s['contact_id']], 'can_help': true}], 'sent': b['shares']};

  Map<String, Object?> requestOf(String temp, {bool released = false, List<Object> shares = const []}) {
    fake
      ..routes['POST /v1/vault/recovery/requests/r1/cancel'] = ((_) => request = {...request!, 'status': 'cancelled'})
      ..routes['POST /v1/vault/recovery/requests/r1/complete'] = ((_) => request = {...request!, 'status': 'completed'});
    return {'id': 'r1', 'status': 'open', 'threshold': 2, 'temp_public_key': temp, 'created_at': when, 'release_at': later,
      'expires_at': later, 'approvals': shares.length, 'released': released, 'shares': shares, 'contacts': [
        for (final (i, n) in names.entries.indexed) {'contact_id': n.key, 'display_name': n.value,
          'state': i < shares.length ? 'approved' : 'pending'}]};
  }

  /// Someone who chose this member as a trusted contact asks for their piece, from [temp].
  Future<void> askMe(VaultIdentity me, VaultIdentity temp) async {
    final made = await makeShareEnvelopes(List.filled(32, 9), 'u2', 2,
      [('u1', me.publicKeyB64), ('u3', me.publicKeyB64), ('u4', me.publicKeyB64)]);
    held = [{'owner_id': 'u2', 'display_name': 'Bob Reyes', 'threshold': 2, 'since': when}];
    incoming = [{'id': 'in9', 'owner_id': 'u2', 'display_name': 'Bob Reyes', 'created_at': when, 'expires_at': later,
      'temp_public_key': temp.publicKeyB64, 'my_envelope': made.first['envelope']}];
    fake
      ..on('POST /v1/vault/recovery/requests/in9/approve', {'request_id': 'in9', 'decision': 'approved'})
      ..on('POST /v1/vault/recovery/requests/in9/decline', {'request_id': 'in9', 'decision': 'declined'});
  }

  bool sent(String call) => fake.requests.any((r) => '${r.method} ${r.url.path}' == call);
}

/// Real cryptography runs in real time, outside the test clock; a spinner on screen means it is still at work.
Future<void> settle(WidgetTester tester, {int rounds = 3}) async {
  for (var i = 0; i < rounds || (i < 200 && find.byType(CircularProgressIndicator).evaluate().isNotEmpty); i++) {
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 40)));
    await tester.pump(const Duration(milliseconds: 100));
  }
  await tester.pumpAndSettle();
}

Future<void> show(WidgetTester tester, VaultServer v, Widget child, {Brightness brightness = Brightness.light,
    double textScale = 1}) async {
  tester.view.physicalSize = const Size(360, 5000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(AgoraScope(services: v.services, child: MaterialApp(debugShowCheckedModeBanner: false,
    theme: AgoraBrand.theme(brightness), home: child, builder: (context, w) => MediaQuery(
      data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(textScale)), child: w!))));
  await settle(tester);
}

Future<void> tap(WidgetTester tester, Finder f) async {
  await tester.tap(f);
  await settle(tester);
}
