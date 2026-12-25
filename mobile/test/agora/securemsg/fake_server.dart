/// A key directory and sealed mailbox like services/agora/modules/securemsg, in memory, which tests can also turn
/// hostile ([FakeSecureServer.devices], [mail] and [history] are open to change). Several members' phones talk to it
/// over the app's real HTTP client. After the web client's mock (web/src/lib/api/mock/securemsg.ts), but this one
/// checks the proofs.
library;

import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:zulip/agora/api/json_http.dart';
import 'package:zulip/agora/auth/token_provider.dart';
import 'package:zulip/agora/auth/token_store.dart';
import 'package:zulip/agora/securemsg/api.dart';
import 'package:zulip/agora/securemsg/base.dart';
import 'package:zulip/agora/securemsg/client.dart';
import 'package:zulip/agora/securemsg/directory.dart' show deviceFingerprint;
import 'package:zulip/agora/securemsg/envelope.dart';
import 'package:zulip/agora/securemsg/models.dart';
import 'package:zulip/agora/securemsg/openpgp/message.dart';
import 'package:zulip/agora/securemsg/session.dart';

const memberNames = {'u_alice': 'Alice Example', 'u_bob': 'Bob Example', 'u_carol': 'Carol Example', 'u_mallory': 'Mallory Example'};

class _Refused implements Exception {
  _Refused(this.status, this.code, this.message, [this.extra = const {}]);
  final int status;
  final String? code;
  final String message;
  final Json extra;
}

class FakeSecureServer {
  /// {device_id, user_id, suite, openpgp_key, fingerprint, state, name, approved_by, recovery_ready_at}
  final devices = <Json>[];

  /// {delivery_id, device_id, user_id, msg: {sender_user_id, mode, header, nonce, ciphertext, sender_device_id}}
  List<Json> mail = [];
  final history = <String, List<Json>>{};

  /// {conv, version, owner, members: {user: invited|joined|declined}}
  final groups = <Json>[];
  final reports = <Json>[];
  final calls = <String>[];
  final _challenges = <String, String>{};
  final _used = <String, String>{};
  final _keyOwner = <String, (String, bool)>{};
  final _cut = <String>{};
  int waitHours = 72;
  bool needsFreshSignIn = false;
  List<String> suites = ['openpgp'];

  /// Answers instead of the server when it returns something, or throws (a lost connection).
  http.Response? Function(String user, String path)? before;

  /// Called after the server did its work: throwing here loses the answer, not the effect.
  void Function(String user, String path)? after;
  int _n = 0;
  String _id(String p) => '${p}_${++_n}';
  String name(String u) => memberNames[u] ?? u;
  void disconnect(String a, String b) => _cut.addAll(['$a|$b', '$b|$a']);

  late final client = MockClient((req) async {
    final user = (req.headers['Authorization'] ?? '').replaceFirst('Bearer dev:', '');
    final path = req.url.path.replaceFirst('/v1/securemsg', '');
    calls.add('$user ${req.method} $path');
    http.Response answer(Object? body, [int status = 200]) =>
      http.Response(jsonEncode(body), status, headers: {'content-type': 'application/json; charset=utf-8'});
    final other = before?.call(user, path);
    if (other != null) return other;
    try {
      final out = await handle(req.method, path, req.body.isEmpty ? {} : obj(jsonDecode(req.body)), user);
      after?.call(user, path);
      return answer(out);
    } on _Refused catch (e) {
      return answer({'detail': e.code == null ? e.message : {'code': e.code, 'message': e.message, ...e.extra}}, e.status);
    }
  });

  Json _pub(Json d) => {'device_id': d['device_id'], 'suite': d['suite'], 'bundle': null, 'openpgp_key': d['openpgp_key'], 'fingerprint': d['fingerprint']};
  Json _own(Json d, {bool restored = false}) => {..._pub(d), 'state': d['state'], 'name': d['name'], 'created_at': '2026-12-20T10:00:00+00:00',
    'last_used': '2026-12-25', 'approved_by_device_id': d['approved_by'], 'recovery_ready_at': d['recovery_ready_at'], 'restored': restored};
  List<Json> live(String u) => [for (final d in devices) if (d['user_id'] == u && d['state'] == 'active') d];
  Json _mine(String me, Object? id, {bool active = true}) {
    final d = devices.where((x) => x['device_id'] == id && x['user_id'] == me && x['state'] != 'revoked').firstOrNull;
    if (d == null) throw _Refused(404, null, 'device not found');
    if (active && d['state'] != 'active') throw _Refused(409, 'device_pending', 'This device is waiting for your approval.');
    return d;
  }
  bool _inGroup(Object? conv, String u) => groups.any((g) => g['conv'] == conv && obj(g['members'])[u] == 'joined');
  bool _mayReach(String a, String b) => a == b || !_cut.contains('$a|$b');

  void _log(Json d, String event, {Json? by, String? statement, Object? signature}) {
    final list = history['${d['user_id']}'] ??= [];
    final e = <String, Object?>{'user_id': d['user_id'], 'seq': list.length + 1, 'event': event, 'device_id': d['device_id'], 'suite': d['suite'],
      'fingerprint': d['fingerprint'], 'at': 1790000000, 'by_device_id': by?['device_id'], 'by_fingerprint': by?['fingerprint'],
      'statement': statement, 'signature': signature, 'prev': list.isEmpty ? '' : list.last['hash']};
    list.add({...e, 'hash': sha256Hex(utf8Bytes(canonicalText(e)))});
  }
  void _retire(Json d) {
    final was = d['state'];
    d['state'] = 'revoked';
    _keyOwner['${d['fingerprint']}'] = ('${d['user_id']}', true);
    mail = [for (final x in mail) if (x['device_id'] != d['device_id']) x];
    if (was == 'active') _log(d, 'removed');
  }

  Future<String> _proof(Json b, String key, String fpr, List<String> parts) async {
    final nonce = _challenges.remove('${b['challenge_id']}');
    if (nonce == null) throw _Refused(422, 'bad_challenge', 'Ask for a new challenge.');
    final said = [...parts, nonce].join('|');
    if (!await checkStatement(utf8Bytes(said), '${b['proof']}', key)) throw _Refused(422, 'bad_proof', 'This device could not prove that it holds the key.');
    return said;
  }

  Future<Object?> handle(String method, String path, Json b, String me) async {
    switch ((method, path)) {
      case ('GET', '/config'):
        return {'suites': suites, 'default_suite': 'openpgp', 'pq_enabled': false, 'retention_days': 14, 'max_devices': 10, 'min_expiry_seconds': 60,
          'message_format': messageFormat, 'max_group_members': 10, 'recovery_wait_hours': waitHours, 'max_device_name': 40,
          'neutral_user_id': 'Agora member', 'max_body_bytes': 100000};
      case ('POST', '/devices/challenge'):
        if (needsFreshSignIn && b['purpose'] != 'approve') throw _Refused(401, 'reauth_required', 'Sign in again.');
        final c = _id('ch');
        final nonce = _challenges[c] = base64Url.encode(randomBytes(32)).replaceAll('=', '');
        return {'challenge_id': c, 'nonce': nonce, 'expires_at': '2026-12-25T10:00:00+00:00'};
      case ('GET', '/devices/me'):
        return {'devices': [for (final d in devices) if (d['user_id'] == me && d['state'] != 'revoked') _own(d)]};
      case ('POST', '/devices'):
        final key = '${b['openpgp_key']}'.trim();
        if (key.contains('PRIVATE KEY')) throw _Refused(422, 'private_key', 'that is a PRIVATE key');
        final fpr = deviceFingerprint('${b['suite']}', key) ?? (throw _Refused(422, 'bad_key', 'That is not a usable public key.'));
        await _proof(b, key, fpr, ['agora-securemsg/register/v1', me, 'openpgp', fpr]);
        if (_keyOwner[fpr] case (final String user, final bool retired)) {
          if (user != me) throw _Refused(422, 'key_in_use', 'This key cannot be used here. Make a new one.');
          if (retired) throw _Refused(422, 'key_removed', 'You removed this key before. Make a new one.');
          return _own(devices.firstWhere((d) => d['fingerprint'] == fpr && d['state'] != 'revoked'), restored: true);
        }
        final first = (history[me] ?? []).isEmpty;
        final d = <String, Object?>{'device_id': _id('dev'), 'user_id': me, 'suite': 'openpgp', 'openpgp_key': key, 'fingerprint': fpr,
          'state': first ? 'active' : 'pending', 'name': b['name'], 'approved_by': null, 'recovery_ready_at': null};
        devices.add(d);
        _keyOwner[fpr] = (me, false);
        if (first) _log(d, 'added');
        return _own(d);
      case ('POST', '/devices/approve'):
        final d = _mine(me, b['device_id'], active: false), by = _mine(me, b['approver_device_id']);
        final said = await _proof(b, '${by['openpgp_key']}', '', ['agora-securemsg/approve/v1', me, '${by['device_id']}', '${by['fingerprint']}',
          '${d['device_id']}', '${d['fingerprint']}']);
        d..['state'] = 'active'..['approved_by'] = by['device_id']..['recovery_ready_at'] = null;
        _log(d, 'approved', by: by, statement: said, signature: b['proof']);
        return _own(d);
      case ('POST', '/devices/recover'):
        final d = _mine(me, b['device_id'], active: false);
        await _proof(b, '${d['openpgp_key']}', '', ['agora-securemsg/recover/v1', me, '${d['device_id']}', '${d['fingerprint']}']);
        d['recovery_ready_at'] ??= DateTime.now().add(Duration(hours: waitHours)).toUtc().toIso8601String();
        return _own(d);
      case ('POST', '/devices/recover/finish'):
        final d = _mine(me, b['device_id'], active: false);
        final at = date(d['recovery_ready_at']);
        if (at == null || at.isAfter(DateTime.now())) throw _Refused(409, 'recovery_wait', 'This device cannot take over yet.');
        for (final x in devices.where((y) => y['user_id'] == me && y != d && y['state'] != 'revoked').toList()) {
          _retire(x);
        }
        d..['state'] = 'active'..['recovery_ready_at'] = null;
        _log(d, 'reset');
        return _own(d);
      case ('PUT', final p) when p.endsWith('/name'):
        final d = _mine(me, p.split('/')[2], active: false)..['name'] = b['name'];
        return _own(d);
      case ('DELETE', final p) when p.startsWith('/devices/'):
        final d = _mine(me, p.split('/')[2], active: false);
        _retire(d);
        return {'revoked': d['device_id']};
      case ('POST', '/bundles/query'):
        final ids = [for (final u in strList(b['user_ids'])) if (_mayReach(me, u)) u];
        return {'users': {for (final u in ids) if (live(u).isNotEmpty) u: [for (final d in live(u)) {..._pub(d), 'added_at': '2026-12-20'}]},
          'info': {for (final u in ids) u: {'display_name': name(u), 'history_seq': history[u]?.length ?? 0, 'history_head': history[u]?.lastOrNull?['hash'] ?? ''}}};
      case ('POST', '/history/query'):
        final u = '${b['user_id']}';
        return {'entries': [for (final e in _mayReach(me, u) ? history[u] ?? const <Json>[] : const <Json>[])
          if (integer(e['seq']) > integer(b['after_seq'])) e]};
      case ('POST', '/contacts/query'):
        final q = str(b['q']).toLowerCase();
        return {'more': false, 'people': [for (final u in memberNames.keys) if (u != me && _mayReach(me, u) && name(u).toLowerCase().contains(q))
          {'user_id': u, 'display_name': name(u), 'has_device': live(u).isNotEmpty}]};
      case ('GET', '/groups'):
        return {'groups': [for (final g in groups) if (obj(g['members'])[me] != null) _view(g, me)]};
      case ('POST', final p) when p.startsWith('/groups'):
        return _groups(p, b, me);
      case ('POST', '/messages'):
        return _send(b, me);
      case ('POST', '/inbox/fetch'):
        final d = _mine(me, b['device_id']);
        final all = [for (final x in mail) if (x['device_id'] == d['device_id']) x];
        final from = b['after'] == null ? 0 : all.indexWhere((x) => x['delivery_id'] == b['after']) + 1;
        final page = all.skip(from).take(integer(b['limit'])).toList();
        return {'next': from + page.length < all.length ? page.last['delivery_id'] : null, 'people': <String, Object?>{},
          'items': [for (final x in page) {...obj(x['msg'])}..remove('sender_device_id')..addAll({'delivery_id': x['delivery_id'], 'wrapped_key': null,
            'expires_at': '2026-12-30T10:00:00+00:00', 'accepted_at': '2026-12-25T10:00:00+00:00', 'sender_device': _senderOf(x)})]};
      case ('POST', '/inbox/ack'):
        final d = _mine(me, b['device_id']), ids = strList(b['delivery_ids']), n = mail.length;
        mail = [for (final x in mail) if (!(ids.contains(x['delivery_id']) && x['device_id'] == d['device_id'])) x];
        return {'deleted': n - mail.length};
      case ('POST', '/reports'):
        reports.add({...b, 'by': me});
        return {'report_id': _id('rep')};
    }
    throw _Refused(404, null, 'no route $method $path');
  }

  Json? _senderOf(Json x) {
    final d = devices.where((y) => y['device_id'] == obj(x['msg'])['sender_device_id']).firstOrNull;
    return d == null ? null : {..._pub(d), 'revoked_at': d['state'] == 'revoked' ? '2026-12-25T10:00:00+00:00' : null};
  }

  Json _view(Json g, String me) => {'conv': g['conv'], 'version': g['version'], 'my_state': obj(g['members'])[me], 'owner_user_id': g['owner'],
    'invited_by': g['owner'] == me ? null : {'user_id': g['owner'], 'display_name': name('${g['owner']}')}, 'created_at': '2026-12-25T10:00:00+00:00',
    'members': [for (final m in obj(g['members']).entries) if (m.value != 'declined')
      {'user_id': m.key, 'display_name': name(m.key), 'state': m.value, 'reachable': _mayReach(me, m.key)}]};

  Object? _groups(String path, Json b, String me) {
    if (path == '/groups') {
      final ids = [for (final u in strList(b['user_ids']).toSet()) if (u != me) u];
      if (ids.length < 2) throw _Refused(422, 'group_needed', 'A group needs at least two other people.');
      final g = <String, Object?>{'conv': 'group-conversation-${++_n}', 'version': 1, 'owner': me,
        'members': <String, Object?>{me: 'joined', for (final u in ids) u: 'invited'}};
      groups.add(g);
      return _view(g, me);
    }
    final g = groups.where((x) => x['conv'] == b['conv'] && obj(x['members'])[me] != null).firstOrNull
      ?? (throw _Refused(422, 'not_in_group', 'You are not in this group.'));
    final members = g['members']! as Map<String, Object?>;
    final act = path.split('/').last;
    if (act == 'accept') members[me] = 'joined';
    if (act == 'decline') members[me] = 'declined';
    if (act == 'invite' || act == 'remove') {
      if (g['owner'] != me) throw _Refused(422, 'not_allowed', 'Only the person who started the group can do this.');
      act == 'invite' ? members['${b['user_id']}'] = 'invited' : members.remove(b['user_id']);
    }
    g['version'] = integer(g['version']) + 1;
    if (act == 'leave') {
      members.remove(me);
      return {'conv': g['conv'], 'left': true};
    }
    return _view(g, me);
  }

  Object? _send(Json b, String me) {
    final header = obj(b['header']);
    if (b['mode'] != 'openpgp' || !setEquals(header.keys.toSet(), {'v', 'suite', 'conv', 'msg'}) || header['v'] != 2) {
      throw _Refused(422, 'bad_message', 'bad header');
    }
    final from = _mine(me, b['sender_device_id']), used = '$me|${header['msg']}';
    if (_used.containsKey(used)) {
      if (_used[used] != b['ciphertext']) throw _Refused(409, 'message_id_used', 'This message id was used before.');
      return {'id': header['msg'], 'expires_at': '2027-01-08T10:00:00+00:00', 'duplicate': true, 'skipped': <Object>[]};
    }
    final to = <Json>[];
    for (final x in objList(b['deliveries'])) {
      final d = devices.where((y) => y['device_id'] == x['device_id'] && y['state'] == 'active' && _mayReach(me, '${y['user_id']}')).firstOrNull;
      if (d == null) throw _Refused(422, 'unknown_device', 'Some devices are not there any more.', {'device_ids': [x['device_id']]});
      to.add(d);
    }
    if ({for (final d in to) if (d['user_id'] != me) d['user_id']}.length > 1 && !_inGroup(header['conv'], me)) {
      throw _Refused(422, 'group_needed', 'Start a group for this.');
    }
    _used[used] = '${b['ciphertext']}';
    final msg = <String, Object?>{'sender_user_id': me, 'mode': 'openpgp', 'header': header, 'nonce': '', 'ciphertext': b['ciphertext'], 'sender_device_id': from['device_id']};
    mail.addAll([for (final d in to) {'delivery_id': _id('dl'), 'device_id': d['device_id'], 'user_id': d['user_id'], 'msg': msg}]);
    return {'id': _id('msg'), 'expires_at': '2027-01-08T10:00:00+00:00', 'duplicate': false, 'skipped': <Object>[]};
  }
}

/// One phone: its private folder and its keychain.
class FakePhone {
  FakePhone(this.server, this.user) : dir = Directory.systemTemp.createTempSync('agora-securemsg-test');

  final FakeSecureServer server;
  final String user;
  final Directory dir;
  final keys = MemoryTokenStore();
  late final session = SecureMessages(JsonHttp(baseUrl: Uri.parse('http://api.test'), tokens: DevTokenProvider('dev:$user'), client: server.client),
    keys, folder: () async => dir);

  Future<SecureDevice> setUp([String name = 'Phone']) => session.create(user, name);

  /// As after the app was closed and opened again.
  Future<SecureDevice?> restart() {
    session.close();
    return session.open(user);
  }
  void throwAway() {
    session.close();
    if (dir.existsSync()) dir.deleteSync(recursive: true);
  }
}

Future<String> direct(SecureDevice d, String user) async => (await d.openDirect(user, memberNames[user]!)).thread;
Future<List<String>> texts(SecureDevice d, String thread) async => [for (final m in (await d.messages(thread)).items) m.body];
List<String> freshOf(SecureDevice d, String user) => [for (final p in d.contact(user).fresh) p.fpr];
List<String> trustedOf(SecureDevice d, String user) => [for (final p in d.contact(user).devices) p.fpr];
Party partyOf(SecureDevice d) => (user: d.userId, device: d.state.deviceId, fpr: d.state.fpr);

/// Posts any bytes signed with [from]'s real key, as a changed client could.
Future<void> sendRaw(FakeSecureServer s, SecureDevice from, List<SecureDevice> to, {String? conv, String? msg, String body = 'x', int? sent,
    int? expiresAt, GroupInfo? group, List<Party>? listed, Uint8List? raw}) async {
  final env = Envelope(conv: conv ?? randomId(), msg: msg ?? randomId(), from: partyOf(from), sent: sent ?? DateTime.now().millisecondsSinceEpoch,
    to: listed ?? ([for (final d in to) partyOf(d)]..sort((a, b) => a.device.compareTo(b.device))), expiresAt: expiresAt, group: group, body: body);
  await s.handle('POST', '/messages', {'mode': 'openpgp', 'header': {'v': 2, 'suite': 'openpgp', 'conv': env.conv, 'msg': env.msg}, 'nonce': '',
    'ciphertext': await sealTo(raw ?? env.encode(), [for (final d in to) d.state.publicKey], await from.vault.me),
    'sender_device_id': from.state.deviceId, 'deliveries': [for (final d in to) {'device_id': d.state.deviceId}]}, from.userId);
}

/// A copy the server keeps, to deliver again later.
Json copyOf(Json x) => obj(jsonDecode(jsonEncode(x)));
PinState stateOf(SecureDevice d, String user, String fpr) => d.state.contacts[user]!.pins.firstWhere((p) => p.fpr == fpr).state;
SecureApi apiOf(FakePhone p) => p.session.api;
