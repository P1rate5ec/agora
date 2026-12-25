/// What the sealed archive holds. Every field name in JSON is the web client's (lib/securemsg/types.ts), so a backup
/// made there can be read here and the other way round. All of it is encrypted on this phone; none is sent to Agora.
library;

import '../api/json_http.dart' show Json, integer, obj, objList, str, strList, strOrNull;

const suiteOpenPgp = 'openpgp';

enum PinState { trusted, fresh, refused, retired }

const _pinNames = {PinState.trusted: 'trusted', PinState.fresh: 'new', PinState.refused: 'refused', PinState.retired: 'retired'};

/// One key of one device of one person, remembered on this phone. `trusted`: messages are encrypted to it and accepted
/// from it. `fresh` ("new"): waits for the member's decision. `refused`: they said no. `retired`: its owner removed it;
/// kept only to check messages it had already signed.
class Pin {
  Pin({required this.fpr, required this.deviceId, required this.openpgpKey, required this.firstSeen, required this.state,
    this.suite = suiteOpenPgp, this.endorsed = false, this.unusable = false});

  Pin.fromJson(Json j) : fpr = str(j['fpr']), deviceId = str(j['device_id']), suite = str(j['suite'], suiteOpenPgp),
    openpgpKey = strOrNull(j['openpgp_key']), firstSeen = integer(j['first_seen']),
    state = _pinNames.entries.firstWhere((e) => e.value == j['state'], orElse: () => _pinNames.entries.elementAt(1)).key,
    endorsed = j['endorsed'] == true, unusable = j['unusable'] == true;

  final String fpr, suite;
  String deviceId;
  String? openpgpKey;
  final int firstSeen;
  PinState state;

  /// The person approved this device from one already trusted here (their signature was checked on this phone).
  final bool endorsed;

  /// The key cannot be used at the moment (it has ended).
  bool unusable;

  Json toJson() => {'fpr': fpr, 'device_id': deviceId, 'suite': suite, 'openpgp_key': openpgpKey, 'bundle': null,
    'first_seen': firstSeen, 'state': _pinNames[state], if (endorsed) 'endorsed': true, if (unusable) 'unusable': true};
}

class Contact {
  Contact({this.name, List<Pin>? pins, this.hist, this.verified, this.alarm}) : pins = pins ?? [];

  Contact.fromJson(Json j) : name = strOrNull(j['name']), pins = [for (final p in objList(j['pins'])) Pin.fromJson(p)],
    hist = j['hist'] == null ? null : (seq: integer(obj(j['hist'])['seq']), head: str(obj(j['hist'])['head'])),
    verified = j['verified'] == null ? null
      : (fprs: strList(obj(j['verified'])['fprs']), at: integer(obj(j['verified'])['at'])),
    alarm = strOrNull(j['alarm']);

  String? name;
  List<Pin> pins;

  /// Where Agora's list of this person's device changes stood when last seen; it may only grow.
  ({int seq, String head})? hist;

  /// The keys the member compared with this person.
  ({List<String> fprs, int at})? verified;

  /// `reset`: they started over with new keys. `history`: the list of changes no longer matches what was seen.
  String? alarm;

  Json toJson() => {'name': name, 'pins': [for (final p in pins) p.toJson()],
    'hist': hist == null ? null : {'seq': hist!.seq, 'head': hist!.head},
    'verified': verified == null ? null : {'fprs': verified!.fprs, 'at': verified!.at}, 'alarm': alarm};
}

typedef Preview = ({String text, String from, int at, int? expiresAt});

class Conversation {
  Conversation({required this.thread, required this.conv, required this.group, required this.members, this.title,
    this.updated = 0, this.unread = 0, this.preview, this.ttl = 0, this.muted = false, this.owner, this.version,
    List<String>? joining, this.left = false}) : joining = joining ?? [];

  factory Conversation.fromJson(Json j) {
    final p = j['preview'] == null ? null : obj(j['preview']);
    return Conversation(thread: str(j['thread']), conv: str(j['conv']), group: j['kind'] == 'group',
      members: [...strList(j['members'])], title: strOrNull(j['title']), updated: integer(j['updated']), unread: integer(j['unread']),
      preview: p == null ? null : (text: str(p['text']), from: str(p['from']), at: integer(p['at']),
        expiresAt: p['expires_at'] == null ? null : integer(p['expires_at'])),
      ttl: integer(j['ttl']), muted: j['muted'] == true, owner: strOrNull(j['owner']),
      version: j['version'] == null ? null : integer(j['version']), joining: [...strList(j['joining'])], left: j['left'] == true);
  }

  /// Key on this phone: `d:` and the user id for one person (whatever conversation ids are used), `g:` and the conversation id for a group.
  final String thread;
  final String conv;
  final bool group;

  /// The other people, as this phone accepted them.
  List<String> members;
  String? title;
  int updated, unread;
  Preview? preview;

  /// Disappearing messages: how long new messages last, in seconds (0: they stay).
  int ttl;
  bool muted;
  String? owner;
  int? version;

  /// People Agora lists in this group whom the member has not accepted yet: nothing is sent until they decide.
  List<String> joining;
  bool left;

  Json toJson() => {'thread': thread, 'conv': conv, 'kind': group ? 'group' : 'direct', 'members': members, 'title': title,
    'updated': updated, 'unread': unread, 'ttl': ttl,
    'preview': preview == null ? null : {'text': preview!.text, 'from': preview!.from, 'at': preview!.at, 'expires_at': preview!.expiresAt},
    if (muted) 'muted': true, 'owner': ?owner, 'version': ?version, if (joining.isNotEmpty) 'joining': joining,
    if (left) 'left': true};
}

class StoredMessage {
  const StoredMessage({required this.id, required this.thread, required this.fromUser, required this.body,
    required this.sent, required this.received, required this.outgoing, this.expiresAt, this.fpr, this.verified,
    this.status, this.error, this.serverExpiresAt, this.missed = const [], this.wire, this.key = '', this.seq = 0});

  StoredMessage.fromJson(Json j, {this.key = '', this.seq = 0}) : id = str(j['id']), thread = str(j['thread']),
    fromUser = str(j['from_user']), body = str(j['body']), sent = integer(j['sent']), received = integer(j['received']),
    outgoing = j['outgoing'] == true, expiresAt = j['expires_at'] == null ? null : integer(j['expires_at']),
    fpr = strOrNull(j['fpr']), verified = j['verified'] as bool?, status = strOrNull(j['status']),
    error = strOrNull(j['error']), serverExpiresAt = strOrNull(j['server_expires_at']), missed = strList(j['missed']),
    wire = j['wire'] == null ? null : obj(j['wire']);

  final String id, thread, fromUser, body;
  final int sent, received;
  final bool outgoing;

  /// Deleted from this phone at this time (set by the sender, inside the signed message).
  final int? expiresAt;

  /// The key that signed it, and whether the member had compared that key when it arrived.
  final String? fpr;
  final bool? verified;

  /// Outgoing: `sending`, `sent` or `failed` (then [error] says why, in plain words).
  final String? status, error;
  final String? serverExpiresAt;

  /// Outgoing: people who did not get a copy (their mailbox is full, or no device yet).
  final List<String> missed;

  /// Outgoing and not confirmed: the exact encrypted message, so trying again cannot send it twice.
  final Json? wire;

  /// Where it is stored (never part of the JSON).
  final String key;
  final int seq;

  /// This message with a new delivery result.
  StoredMessage delivered({required String status, String? error, Json? wire, String? serverExpiresAt, List<String>? missed}) =>
    StoredMessage(id: id, thread: thread, fromUser: fromUser, body: body, sent: sent, received: received, outgoing: outgoing,
      expiresAt: expiresAt, fpr: fpr, verified: verified, status: status, error: error, wire: wire,
      serverExpiresAt: serverExpiresAt ?? this.serverExpiresAt, missed: missed ?? this.missed, key: key, seq: seq);

  Json toJson({bool withWire = true}) => {'id': id, 'thread': thread, 'kind': 'msg', 'from_user': fromUser, 'body': body, 'sent': sent,
    'received': received, 'outgoing': outgoing, 'expires_at': expiresAt, 'fpr': ?fpr, 'verified': ?verified, 'status': ?status,
    'error': ?error, 'server_expires_at': ?serverExpiresAt, if (missed.isNotEmpty) 'missed': missed,
    if (withWire) 'wire': ?wire};
}

/// A message kept aside, still encrypted, because its key or its sender is not one the member accepted.
class HeldItem {
  const HeldItem({required this.item, required this.fromUser, required this.reason, required this.at, this.thread});

  HeldItem.fromJson(Json j) : item = obj(j['item']), fromUser = str(j['from_user']), reason = str(j['reason']),
    at = integer(j['at']), thread = strOrNull(j['thread']);

  /// The mailbox item as Agora sent it, with the fingerprint computed on this phone.
  final Json item;
  final String fromUser;

  /// `new_key`, `refused_key`, `unknown_sender` or `group`.
  final String reason;
  final int at;
  final String? thread;

  Json get device => obj(item['sender_device']);
  String get fpr => str(device['fingerprint']);
  Json toJson() => {'item': item, 'from_user': fromUser, 'reason': reason, 'at': at, 'thread': thread};
}

/// This device: `active`, `pending` (waits for approval from another device) or `removed`.
class VaultState {
  VaultState({required this.userId, required this.deviceId, required this.deviceState, required this.created,
    required this.privateKey, required this.publicKey, required this.fpr, required this.namesKey,
    Map<String, Contact>? contacts, Map<String, Conversation>? conversations, Map<String, String>? convs,
    this.nextSeq = 1, Json? prefs, this.backupAt})
    : contacts = contacts ?? {}, conversations = conversations ?? {}, convs = convs ?? {}, prefs = prefs ?? {'idle_minutes': 15};

  factory VaultState.fromJson(Json j) => VaultState(userId: str(j['user_id']), deviceId: str(j['device_id']),
    deviceState: str(j['device_state']), created: integer(j['created']), privateKey: str(obj(j['pgp'])['privateKey']),
    publicKey: str(obj(j['pgp'])['publicKey']), fpr: str(j['fpr']), namesKey: str(j['names_key']),
    contacts: {for (final e in obj(j['contacts']).entries) e.key: Contact.fromJson(obj(e.value))},
    conversations: {for (final e in obj(j['conversations']).entries) e.key: Conversation.fromJson(obj(e.value))},
    convs: {for (final e in obj(j['convs']).entries) e.key: str(e.value)}, nextSeq: integer(j['next_seq']),
    prefs: obj(j['prefs']), backupAt: j['backup_at'] == null ? null : integer(j['backup_at']));

  final String userId, deviceId;
  String deviceState;
  final int created;

  /// Armored private key. It has no passphrase of its own here: the whole record is sealed.
  final String privateKey, publicKey;
  final String fpr;

  /// Random key that turns message and conversation ids into the opaque record names used on disk.
  final String namesKey;
  Map<String, Contact> contacts;
  Map<String, Conversation> conversations;

  /// Conversation id -> thread.
  Map<String, String> convs;
  int nextSeq;

  /// The web client's settings, kept as they are for its backups.
  final Json prefs;
  int? backupAt;

  Contact contact(String user) => contacts[user] ??= Contact();
  String nameOf(String user) => user == userId ? 'You' : contacts[user]?.name ?? 'Unknown member';

  Json toJson() => {'v': 2, 'mode': suiteOpenPgp, 'user_id': userId, 'device_id': deviceId, 'device_state': deviceState,
    'created': created, 'pgp': {'privateKey': privateKey, 'publicKey': publicKey}, 'fpr': fpr, 'names_key': namesKey,
    'contacts': {for (final e in contacts.entries) e.key: e.value.toJson()},
    'conversations': {for (final e in conversations.entries) e.key: e.value.toJson()}, 'convs': convs,
    'next_seq': nextSeq, 'prefs': prefs, 'backup_at': backupAt};
}
