/// Typed client for `services/agora/modules/vault/router.py` and `recovery_router.py`. Only ciphertext, wrapped keys
/// and public keys go through here: notes, files, the vault key and recovery keys never leave the phone readable.
library;

import '../api/json_http.dart';

/// When the sealed value was stamped. [methods]: Agora's own record (`local_chain`) and outside time services.
class SealTime {
  const SealTime(this.at, [this.methods = const {}]);

  static SealTime? fromJson(Object? v) {
    final at = date(v is Map ? v['at'] : v);
    return at == null ? null : SealTime(at, {
      if (v is Map && v['methods'] is Map) for (final e in (v['methods'] as Map).entries) '${e.key}': '${e.value}'});
  }

  final DateTime at;
  final Map<String, String> methods;
}

/// Anything encrypted with an entry key: an entry, or what a share delivers.
abstract class SealedContent {
  String get ciphertext;
  String get nonce;

  /// The content commitment (field name kept from the API); see [commitAlg].
  String get sha256;

  /// `hmac-sha256-salted/v2`, or `sha256` for entries from older app versions.
  String get commitAlg;
  Json? get encryptedMeta;
}

class VaultEntry implements SealedContent {
  const VaultEntry({required this.id, this.kind = 'idea', this.sha256 = '', this.commitAlg = 'sha256', this.timestamp,
    this.createdAt, this.activeShares = 0, this.encryptedMeta, this.ciphertext = '', this.nonce = '',
    this.ownerWrappedKey});

  factory VaultEntry.fromJson(Json j) => VaultEntry(id: str(j['id']), kind: str(j['kind'], 'idea'),
    sha256: str(j['sha256']), commitAlg: str(j['commit_alg'], 'sha256'), timestamp: SealTime.fromJson(j['timestamp']),
    createdAt: date(j['created_at']), activeShares: integer(j['active_shares']),
    encryptedMeta: j['encrypted_meta'] is Map ? obj(j['encrypted_meta']) : null,
    ciphertext: str(j['ciphertext']), nonce: str(j['nonce']),
    ownerWrappedKey: j['owner_wrapped_key'] is Map ? obj(j['owner_wrapped_key']) : null);

  final String id;
  final String kind;
  @override
  final String sha256;
  @override
  final String commitAlg;

  /// Null until the entry is stamped (the server retries when stamping was not possible at once).
  final SealTime? timestamp;
  final DateTime? createdAt;

  /// People who can open it now (in lists only).
  final int activeShares;
  @override
  final Json? encryptedMeta;

  /// Empty in lists.
  @override
  final String ciphertext;
  @override
  final String nonce;
  final Json? ownerWrappedKey;
}

class VaultShare {
  const VaultShare({required this.id, this.ownerId = '', this.recipientId = '', this.ownerName, this.recipientName,
    this.expiresAt, this.revokedAt, this.state = 'active', this.views, this.watermarkId = '',
    this.recipientKeyChanged = false});

  factory VaultShare.fromJson(Json j) => VaultShare(id: str(j['id']), ownerId: str(j['owner_id']),
    recipientId: str(j['recipient_id']), ownerName: strOrNull(j['owner_name']),
    recipientName: strOrNull(j['recipient_name']), expiresAt: date(j['expires_at']), revokedAt: date(j['revoked_at']),
    state: str(j['state'], 'active'), views: j['views'] == null ? null : integer(j['views']),
    watermarkId: str(j['watermark_id']), recipientKeyChanged: boolean(j['recipient_key_changed']));

  final String id;
  final String ownerId;
  final String recipientId;
  final String? ownerName;
  final String? recipientName;
  final DateTime? expiresAt;
  final DateTime? revokedAt;

  /// active | expired | revoked | unavailable
  final String state;

  /// How often the encrypted copy was delivered to the recipient.
  final int? views;
  final String watermarkId;

  /// The recipient replaced the key this share was locked to.
  final bool recipientKeyChanged;
}

/// `GET /vault/shares/{id}/content`. Every call is noted in the owner's history.
class SharedContent implements SealedContent {
  SharedContent.fromJson(Json j) : sha256 = str(j['sha256']), commitAlg = str(j['commit_alg'], 'sha256'),
    ciphertext = str(j['ciphertext']), nonce = str(j['nonce']),
    encryptedMeta = j['encrypted_meta'] is Map ? obj(j['encrypted_meta']) : null, wrappedKey = obj(j['wrapped_key']),
    watermarkId = str(j['watermark_id']), recipientKeyChanged = boolean(j['recipient_key_changed']);

  @override
  final String sha256;
  @override
  final String commitAlg;
  @override
  final String ciphertext;
  @override
  final String nonce;
  @override
  final Json? encryptedMeta;
  final Json wrappedKey;
  final String watermarkId;
  final bool recipientKeyChanged;
}

class AccessEvent {
  AccessEvent.fromJson(Json j) : name = strOrNull(j['name']), action = str(j['action']), at = date(j['at']);

  final String? name;
  final String action;
  final DateTime? at;
}

/// A contact's key and what this member checked (`GET /vault/keys/{id}/fingerprint`).
class ContactKey {
  ContactKey.fromJson(Json j) : publicKey = str(j['public_key']), fingerprint = strOrNull(j['fingerprint']),
    changedAt = date(j['changed_at']), recentlyChanged = boolean(j['recently_changed']),
    verifiedFingerprint = strOrNull(j['verified_fingerprint']), verifiedAt = date(j['verified_at']),
    status = str(j['status'], 'unverified');

  final String publicKey;

  /// As the server reports it; the phone always computes its own from [publicKey].
  final String? fingerprint;
  final DateTime? changedAt;
  final bool recentlyChanged;
  final String? verifiedFingerprint;
  final DateTime? verifiedAt;
  final String status;
}

class KeyHistoryItem {
  KeyHistoryItem.fromJson(Json j) : fingerprint = str(j['fingerprint']), createdAt = date(j['created_at']),
    retiredAt = date(j['retired_at']);

  final String fingerprint;
  final DateTime? createdAt;
  final DateTime? retiredAt;
}

/// The recovery backup: ciphertext the server cannot open.
class StoredBackup {
  StoredBackup.fromJson(Json j) : ciphertext = str(j['ciphertext']), nonce = str(j['nonce']),
    keyCheck = str(j['key_check']), updatedAt = date(j['updated_at']), keyFingerprint = strOrNull(j['key_fingerprint']),
    previous = [for (final p in objList(j['previous'])) StoredBackup.fromJson(p)], canChange = j['can_change'] != false;

  /// Which vault key it holds; null for an old backup nobody can place.
  final String? keyFingerprint;

  /// Backups of earlier vault keys, newest first. Each opens only with the recovery key made for it.
  final List<StoredBackup> previous;

  /// Signed in recently enough to replace or delete it.
  final bool canChange;

  final String ciphertext;
  final String nonce;
  final String keyCheck;
  final DateTime? updatedAt;
}

/// What Agora's own record says about a proof file. [outside]: complete | pending | none.
typedef StampRecord = ({bool recorded, DateTime? at, String outside});

class RecoveryContact {
  RecoveryContact.fromJson(Json j) : id = str(j['contact_id']), name = str(j['display_name']),
    canHelp = j['can_help'] != false, keyChanged = boolean(j['key_changed']), state = str(j['state'], 'pending');

  final String id;
  final String name;
  final bool canHelp;

  /// Their piece was made for a key they no longer use.
  final bool keyChanged;

  /// In a request: pending | approved | declined
  final String state;
}

class RecoveryContacts {
  RecoveryContacts.fromJson(Json j) : threshold = integer(j['threshold']), matchesBackup = boolean(j['matches_backup']),
    contacts = [for (final c in objList(j['contacts'])) RecoveryContact.fromJson(c)];

  final int threshold;
  final bool matchesBackup;
  final List<RecoveryContact> contacts;
}

class RecoveryRequest {
  RecoveryRequest.fromJson(Json j) : id = str(j['id']), status = str(j['status']), threshold = integer(j['threshold']),
    tempPublicKey = str(j['temp_public_key']), releaseAt = date(j['release_at']), expiresAt = date(j['expires_at']),
    approvals = integer(j['approvals']), released = boolean(j['released']),
    contacts = [for (final c in objList(j['contacts'])) RecoveryContact.fromJson(c)], shares = objList(j['shares']);

  final String id;
  final String status;
  final int threshold;
  final String tempPublicKey;
  final DateTime? releaseAt;
  final DateTime? expiresAt;
  final int approvals;
  final bool released;
  final List<RecoveryContact> contacts;
  final List<Json> shares;

  bool get isOpen => status == 'open';
}

/// Someone who chose this member as a trusted contact.
class HeldShare {
  HeldShare.fromJson(Json j) : ownerId = str(j['owner_id']), name = str(j['display_name']);

  final String ownerId;
  final String name;
}

class IncomingRequest {
  IncomingRequest.fromJson(Json j) : id = str(j['id']), ownerId = str(j['owner_id']), name = str(j['display_name']),
    createdAt = date(j['created_at']), tempPublicKey = str(j['temp_public_key']), myEnvelope = obj(j['my_envelope']);

  final String id;
  final String ownerId;
  final String name;
  final DateTime? createdAt;
  final String tempPublicKey;
  final Json myEnvelope;
}

String _e(String id) => Uri.encodeComponent(id);

class VaultClient {
  VaultClient(this.http);

  final JsonHttp http;
  static const _v = '/v1/vault';

  /// Entries per page.
  static const page = 50;

  // Keys
  /// Replacing an existing key needs [expectedFingerprint] (the fingerprint of the key being replaced; 409 `key_exists`
  /// otherwise, with `current_fingerprint`) and a recent sign-in (401 `reauth_required`). Sending the registered key
  /// again changes nothing. Returns when the account's key last changed.
  Future<DateTime?> putKey(String publicKeyB64, {String? expectedFingerprint}) async =>
    date(obj(await http.put('$_v/keys/me', body: {'public_key': publicKeyB64,
      'expected_fingerprint': ?expectedFingerprint}))['changed_at']);

  Future<List<KeyHistoryItem>> keyHistory() async =>
    [for (final k in objList(await http.get('$_v/keys/me/history'))) KeyHistoryItem.fromJson(k)];

  Future<ContactKey> contactKey(String userId) async =>
    ContactKey.fromJson(obj(await http.get('$_v/keys/${_e(userId)}/fingerprint')));

  Future<void> verifyKey(String userId, String fingerprint) =>
    http.post('$_v/keys/${_e(userId)}/verify', body: {'fingerprint': fingerprint});

  Future<void> unverifyKey(String userId) => http.delete('$_v/keys/${_e(userId)}/verify');

  // Entries
  Future<int?> maxContentBytes() async {
    final n = integer(obj(await http.get('$_v/limits'))['max_content_bytes']);
    return n > 0 ? n : null;
  }

  Future<VaultEntry> create(Map<String, Object?> body) async =>
    VaultEntry.fromJson(obj(await http.post('$_v/entries', body: body)));

  Future<List<VaultEntry>> entries({int offset = 0}) async => [
    for (final e in objList(await http.get('$_v/entries', query: {'limit': page, 'offset': offset})))
      VaultEntry.fromJson(e)];

  Future<VaultEntry> entry(String id) async => VaultEntry.fromJson(obj(await http.get('$_v/entries/${_e(id)}')));

  Future<void> remove(String id) => http.delete('$_v/entries/${_e(id)}');

  /// After a key change: this member's copy of the entry key, locked to the current key.
  Future<void> rewrap(String id, Json ownerWrappedKey) =>
    http.put('$_v/entries/${_e(id)}/owner-key', body: {'owner_wrapped_key': ownerWrappedKey});

  Future<Json> proof(String id) async => obj(await http.get('$_v/entries/${_e(id)}/proof'));

  /// Asks Agora's record about [stamp] (from [checkProof]): only that vouches for a date.
  Future<StampRecord> checkStamp(Json stamp) async {
    final j = obj(await http.post('$_v/proofs/check', body: stamp));
    return (recorded: boolean(j['recorded']), at: date(j['at']), outside: str(j['outside'], 'none'));
  }

  Future<List<AccessEvent>> accessLog(String id) async =>
    [for (final a in objList(await http.get('$_v/entries/${_e(id)}/access-log'))) AccessEvent.fromJson(a)];

  // Shares
  Future<VaultShare> share(String entryId, {required String recipientId, required Json wrappedKey, required int hours,
      required String recipientFingerprint, required bool acknowledgeKeyChange}) async =>
    VaultShare.fromJson(obj(await http.post('$_v/entries/${_e(entryId)}/shares', body: {
      'recipient_id': recipientId, 'wrapped_key': wrappedKey, 'expires_in_hours': hours,
      'recipient_fingerprint': recipientFingerprint, 'acknowledge_key_change': acknowledgeKeyChange})));

  Future<List<VaultShare>> shares(String entryId) async =>
    [for (final s in objList(await http.get('$_v/entries/${_e(entryId)}/shares'))) VaultShare.fromJson(s)];

  Future<void> revoke(String shareId) => http.post('$_v/shares/${_e(shareId)}/revoke');

  Future<List<VaultShare>> sharedWithMe() async =>
    [for (final s in objList(await http.get('$_v/shared-with-me'))) VaultShare.fromJson(s)];

  Future<SharedContent> openShare(String shareId) async =>
    SharedContent.fromJson(obj(await http.get('$_v/shares/${_e(shareId)}/content')));

  // Recovery
  /// Null when no recovery key is set up.
  Future<StoredBackup?> backup() async {
    try {
      return StoredBackup.fromJson(obj(await http.get('$_v/keys/me/backup')));
    } on AgoraApiException catch (e) {
      if (e.statusCode == 404) return null;
      rethrow;
    }
  }

  /// [replaces]: the `key_check` of the backup the member was shown (409 when it is another one by now). Replacing
  /// needs a recent sign-in.
  Future<StoredBackup> putBackup(Json body, {required String keyFingerprint, String? replaces}) async =>
    StoredBackup.fromJson(obj(await http.put('$_v/keys/me/backup', body: {...body, 'key_fingerprint': keyFingerprint,
      'expected_key_check': ?replaces})));

  Future<void> deleteEarlierBackups() => http.delete('$_v/keys/me/backup/previous');

  Future<void> deleteBackup() => http.delete('$_v/keys/me/backup');

  Future<RecoveryContacts> recoveryContacts() async =>
    RecoveryContacts.fromJson(obj(await http.get('$_v/recovery/contacts')));

  Future<void> putRecoveryContacts(int threshold, List<Json> shares) =>
    http.put('$_v/recovery/contacts', body: {'threshold': threshold, 'shares': shares});

  Future<void> deleteRecoveryContacts() => http.delete('$_v/recovery/contacts');

  Future<List<HeldShare>> held() async =>
    [for (final h in objList(await http.get('$_v/recovery/held'))) HeldShare.fromJson(h)];

  /// Stop being someone's trusted contact: this member's piece is deleted and they are told.
  Future<void> stopHolding(String ownerId) => http.delete('$_v/recovery/held/${_e(ownerId)}');

  Future<void> createRequest(String tempPublicKey) =>
    http.post('$_v/recovery/requests', body: {'temp_public_key': tempPublicKey});

  Future<RecoveryRequest?> myRequest() async {
    final r = await http.get('$_v/recovery/requests/mine');
    return r is Map ? RecoveryRequest.fromJson(obj(r)) : null;
  }

  Future<List<IncomingRequest>> incoming() async =>
    [for (final r in objList(await http.get('$_v/recovery/requests/incoming'))) IncomingRequest.fromJson(r)];

  Future<void> cancelRequest(String id) => http.post('$_v/recovery/requests/${_e(id)}/cancel');

  Future<void> completeRequest(String id) => http.post('$_v/recovery/requests/${_e(id)}/complete');

  Future<void> approve(String id, Json envelope) =>
    http.post('$_v/recovery/requests/${_e(id)}/approve', body: {'envelope': envelope});

  Future<void> decline(String id) => http.post('$_v/recovery/requests/${_e(id)}/decline');
}
