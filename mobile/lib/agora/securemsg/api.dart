/// The routes of services/agora/modules/securemsg/router.py. The server is a public-key directory plus a sealed
/// mailbox: it never receives a private key or readable text. Other people's ids travel in request bodies only.
library;

import '../api/json_http.dart';

/// A device as the key directory lists it. Never a source of trust: see trust.dart.
class ListedDevice {
  const ListedDevice({required this.deviceId, required this.suite, required this.openpgpKey, required this.fingerprint});

  ListedDevice.fromJson(Json j) : deviceId = str(j['device_id']), suite = str(j['suite']),
    openpgpKey = strOrNull(j['openpgp_key']), fingerprint = str(j['fingerprint']);

  final String deviceId, suite, fingerprint;
  final String? openpgpKey;

  ListedDevice withFingerprint(String fpr) =>
    ListedDevice(deviceId: deviceId, suite: suite, openpgpKey: openpgpKey, fingerprint: fpr);
}

class OwnDevice extends ListedDevice {
  OwnDevice.fromJson(super.j) : state = str(j['state']), name = str(j['name']), createdAt = date(j['created_at']),
    lastUsed = strOrNull(j['last_used']), approvedBy = strOrNull(j['approved_by_device_id']),
    recoveryReadyAt = date(j['recovery_ready_at']), restored = j['restored'] == true, super.fromJson();

  /// `active` or `pending`.
  final String state, name;
  final DateTime? createdAt, recoveryReadyAt;
  final String? lastUsed, approvedBy;
  final bool restored;
}

class SecureConfig {
  SecureConfig.fromJson(Json j) : suites = strList(j['suites']), retentionDays = integer(j['retention_days']),
    maxGroup = integer(j['max_group_members']), recoveryWaitHours = integer(j['recovery_wait_hours']);

  /// The server's own defaults, for reading and writing while its answer is not known (offline). It checks every limit.
  const SecureConfig.offline() : suites = const ['openpgp'], retentionDays = 14, maxGroup = 10, recoveryWaitHours = 24;

  final List<String> suites;
  final int retentionDays, maxGroup, recoveryWaitHours;
}

typedef Person = ({String userId, String name, bool hasDevice});

typedef GroupPerson = ({String userId, String name, bool joined, bool reachable});

class SecureGroup {
  SecureGroup.fromJson(Json j) : conv = str(j['conv']), version = integer(j['version']), myState = str(j['my_state']),
    owner = str(j['owner_user_id']), invitedBy = strOrNull(obj(j['invited_by'])['display_name']),
    members = [for (final m in objList(j['members'])) (userId: str(m['user_id']), name: str(m['display_name']),
      joined: m['state'] == 'joined', reachable: m['reachable'] == true)];

  final String conv, owner;

  /// `invited`, `joined` or `declined`.
  final String myState;
  final int version;
  final String? invitedBy;
  final List<GroupPerson> members;
}

typedef Challenge = ({String id, String nonce});
typedef InboxPage = ({List<Json> items, String? next});

class SecureApi {
  const SecureApi(this.http);

  final JsonHttp http;
  static const _base = '/v1/securemsg';

  Future<Json> _post(String path, Json body) async => obj(await http.post('$_base$path', body: body));

  Future<SecureConfig> config() async => SecureConfig.fromJson(obj(await http.get('$_base/config')));

  Future<Challenge> challenge(String purpose) async {
    final c = await _post('/devices/challenge', {'purpose': purpose});
    return (id: str(c['challenge_id']), nonce: str(c['nonce']));
  }
  Future<OwnDevice> register({required String key, required String name, required String challengeId, required String proof}) async =>
    OwnDevice.fromJson(await _post('/devices', {'suite': 'openpgp', 'openpgp_key': key, 'name': name,
      'challenge_id': challengeId, 'proof': proof}));
  Future<List<OwnDevice>> myDevices() async =>
    [for (final d in objList(obj(await http.get('$_base/devices/me'))['devices'])) OwnDevice.fromJson(d)];
  Future<OwnDevice> rename(String deviceId, String name) async =>
    OwnDevice.fromJson(obj(await http.put('$_base/devices/${Uri.encodeComponent(deviceId)}/name', body: {'name': name})));
  Future<OwnDevice> approve({required String deviceId, required String approver, required String challengeId, required String proof}) async =>
    OwnDevice.fromJson(await _post('/devices/approve', {'device_id': deviceId, 'approver_device_id': approver,
      'challenge_id': challengeId, 'proof': proof}));
  Future<OwnDevice> recover({required String deviceId, required String challengeId, required String proof}) async =>
    OwnDevice.fromJson(await _post('/devices/recover', {'device_id': deviceId, 'challenge_id': challengeId, 'proof': proof}));
  Future<OwnDevice> finishRecovery(String deviceId) async =>
    OwnDevice.fromJson(await _post('/devices/recover/finish', {'device_id': deviceId}));
  Future<void> revoke(String deviceId) async => http.delete('$_base/devices/${Uri.encodeComponent(deviceId)}');

  /// {users: {id: [device]}, info: {id: {display_name, history_seq, history_head}}}
  Future<Json> bundles(List<String> users, String? conv) => _post('/bundles/query', {'user_ids': users, 'conv': ?conv});
  Future<List<Json>> history(String user, int after, String? conv) async =>
    objList((await _post('/history/query', {'user_id': user, 'after_seq': after, 'conv': ?conv}))['entries']);
  Future<({List<Person> people, bool more})> people(String q) async {
    final r = await _post('/contacts/query', {if (q.isNotEmpty) 'q': q});
    return (more: r['more'] == true, people: <Person>[for (final p in objList(r['people']))
      (userId: str(p['user_id']), name: str(p['display_name']), hasDevice: p['has_device'] == true)]);
  }

  Future<List<SecureGroup>> groups() async =>
    [for (final g in objList(obj(await http.get('$_base/groups'))['groups'])) SecureGroup.fromJson(g)];
  Future<SecureGroup> createGroup(List<String> users) async => SecureGroup.fromJson(await _post('/groups', {'user_ids': users}));

  /// [action]: accept or decline.
  Future<SecureGroup> groupAct(String action, String conv) async => SecureGroup.fromJson(await _post('/groups/$action', {'conv': conv}));
  Future<void> leaveGroup(String conv) => _post('/groups/leave', {'conv': conv});

  /// [action]: invite or remove.
  Future<SecureGroup> groupMember(String action, String conv, String user) async =>
    SecureGroup.fromJson(await _post('/groups/$action', {'conv': conv, 'user_id': user}));

  /// {id, expires_at, duplicate, skipped: [{device_id, reason}]}
  Future<Json> send(Json message) => _post('/messages', message);
  Future<InboxPage> fetch(String deviceId, String? after) async {
    final r = await _post('/inbox/fetch', {'device_id': deviceId, 'limit': 50, 'after': ?after});
    return (items: objList(r['items']), next: strOrNull(r['next']));
  }
  Future<void> ack(String deviceId, List<String> ids) => _post('/inbox/ack', {'device_id': deviceId, 'delivery_ids': ids});
  Future<void> report({required String user, required String reason, required String note, required List<Json> messages}) =>
    _post('/reports', {'user_id': user, 'reason': reason, if (note.isNotEmpty) 'note': note, 'messages': messages});
}
