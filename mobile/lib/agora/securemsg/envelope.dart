/// The signed message format `agora-pgp/v2` (services/agora/modules/securemsg/envelope.py is the reference; server,
/// web and phone share the vectors in services/tests/securemsg/agora-pgp-v2.json). What is signed says which
/// conversation, which message, who sent it from which key, every device it is for, when, until when, and in a group
/// the title and members. Reading is strict: anything that is not exactly this is not an Agora message.
library;

import 'dart:convert';
import 'dart:typed_data';

import 'base.dart';
import 'openpgp/bytes.dart' show be, ByteReader;

const messageFormat = 'agora-pgp/v2';
const maxBodyBytes = 100000;
const maxTitle = 80;
const maxGroup = 10;
const padBuckets = [256, 1024, 4096, 16384, 65536, 262144];
const maxFuture = 5 * 60000;
const maxAge = 31 * 86400000;
const _minSent = 1704067200000; // 2024-01-01T00:00:00Z
const _minute = 60000, _day = 86400000;
final _conv = RegExp(r'^[A-Za-z0-9_-]{8,64}$');
final _msg = RegExp(r'^[A-Za-z0-9_-]{8,64}={0,2}$');
final _id = RegExp(r'^[A-Za-z0-9_.:@-]{1,64}$');
final _fpr = RegExp(r'^(?:[0-9A-F]{40}|[0-9A-F]{64})$');

/// Python's `str.strip()` with no arguments and JavaScript differ on what is blank; the format names four characters.
final _blank = RegExp(r'^[ \t\r\n]*$');

typedef Party = ({String user, String device, String fpr});
typedef GroupInfo = ({String title, List<String> members, int version});

class Envelope {
  const Envelope({required this.conv, required this.msg, required this.from, required this.to, required this.sent,
    required this.expiresAt, required this.group, required this.body});

  final String conv, msg;
  final Party from;
  final List<Party> to;

  /// Milliseconds since 1970.
  final int sent;
  final int? expiresAt;
  final GroupInfo? group;
  final String body;

  Map<String, Object?> toJson() => {
    'v': 2, 't': messageFormat, 'conv': conv, 'msg': msg, 'from': _party(from), 'to': [for (final p in to) _party(p)],
    'sent': sent, 'expires_at': expiresAt, 'body': body,
    'group': group == null ? null : {'title': group!.title, 'members': group!.members, 'version': group!.version},
  };
  static Map<String, Object?> _party(Party p) => {'user': p.user, 'device': p.device, 'fpr': p.fpr};

  static Envelope _fromChecked(Map<String, Object?> m) {
    Party party(Object? v) {
      final p = v! as Map<String, Object?>;
      return (user: p['user']! as String, device: p['device']! as String, fpr: p['fpr']! as String);
    }
    final g = m['group'] as Map<String, Object?>?;
    return Envelope(conv: m['conv']! as String, msg: m['msg']! as String, from: party(m['from']),
      to: [for (final p in m['to']! as List) party(p)], sent: m['sent']! as int, expiresAt: m['expires_at'] as int?,
      group: g == null ? null : (title: g['title']! as String, members: (g['members']! as List).cast(), version: g['version']! as int),
      body: m['body']! as String);
  }

  /// Sorts recipients and members, and checks every limit. Throws [BadMessage].
  static Envelope build({required String conv, required String msg, required Party from, required List<Party> to,
      required int sent, required int? expiresAt, required GroupInfo? group, required String body}) {
    final env = Envelope(conv: conv, msg: msg, from: from, sent: sent, expiresAt: expiresAt, body: body,
      to: [...to]..sort((a, b) => a.device.compareTo(b.device)),
      group: group == null ? null : (title: group.title, members: [...group.members]..sort(), version: group.version));
    final p = problem(env.toJson());
    if (p != null) throw BadMessage(p);
    return env;
  }

  /// The exact bytes to sign and encrypt: length, canonical JSON, zero padding to the smallest bucket.
  Uint8List encode() => padBytes(utf8Bytes(canonicalText(toJson())));

  /// Strict inverse of [encode]: any other byte string for the same content is refused.
  static Envelope decode(Uint8List padded) {
    if (!padBuckets.contains(padded.length)) throw const BadMessage('padding');
    final n = ByteReader(padded).num(4);
    if (n > padded.length - 4 || padBuckets.firstWhere((b) => b >= n + 4) != padded.length
        || padded.skip(4 + n).any((x) => x != 0)) {
      throw const BadMessage('padding');
    }
    final raw = Uint8List.sublistView(padded, 4, 4 + n);
    final Object? value;
    try {
      value = jsonDecode(utf8.decode(raw));
    } on FormatException {
      throw const BadMessage('json');
    }
    // Compared as bytes: the text decoder drops a byte-order mark without saying so.
    if (!sameBytes(utf8Bytes(canonicalText(value)), raw)) throw const BadMessage('encoding');
    final p = problem(value);
    if (p != null) throw BadMessage(p);
    return _fromChecked(value! as Map<String, Object?>);
  }
}

Uint8List padBytes(List<int> data) {
  for (final size in padBuckets) {
    if (size >= data.length + 4) return Uint8List(size)..setAll(0, be(data.length, 4))..setAll(4, data);
  }
  throw const BadMessage('too large');
}

bool _is(Object? v, RegExp rx) => v is String && rx.hasMatch(v);
bool _int(Object? v) => v is int && v >= 0 && v <= 9007199254740991;
bool _keys(Object? v, Set<String> keys) => v is Map<String, Object?> && v.length == keys.length && v.keys.every(keys.contains);
bool _party(Object? v) => _keys(v, const {'user', 'device', 'fpr'})
  && _is((v as Map)['user'], _id) && _is(v['device'], _id) && _is(v['fpr'], _fpr);
bool _rising(List<Object?> a) =>
  [for (var i = 1; i < a.length; i++) (a[i - 1]! as String).compareTo(a[i]! as String) < 0].every((x) => x);

/// No half of a surrogate pair on its own: such text has no UTF-8 form.
bool wellFormed(String s) => !s.runes.any((r) => r >= 0xD800 && r <= 0xDFFF);

/// Why [env] is not a valid envelope (shape and limits only), or null.
String? problem(Object? env) {
  if (!_keys(env, const {'body', 'conv', 'expires_at', 'from', 'group', 'msg', 'sent', 't', 'to', 'v'})) return 'fields';
  final e = env! as Map<String, Object?>;
  if (e['v'] is! int || e['v'] != 2 || e['t'] != messageFormat) return 'version';
  if (!_is(e['conv'], _conv) || !_is(e['msg'], _msg)) return 'ids';
  final to = e['to'], from = e['from'];
  if (!_party(from) || to is! List || to.isEmpty || to.length > 100 || !to.every(_party)) return 'people';
  final devices = [for (final d in to) (d as Map)['device']];
  if (!_rising(devices) || devices.contains((from! as Map)['device'])) return 'people';
  final sent = e['sent'], ends = e['expires_at'];
  if (!_int(sent) || (sent! as int) < _minSent) return 'time';
  if (ends != null && !(_int(ends) && (sent as int) + _minute <= (ends as int) && ends <= sent + 365 * _day)) return 'time';
  if (_groupProblem(e['group'], {(from as Map)['user'], for (final d in to) (d as Map)['user']})) return 'group';
  final body = e['body'];
  if (body is! String || _blank.hasMatch(body) || !wellFormed(body) || utf8.encode(body).length > maxBodyBytes) return 'body';
  return null;
}

bool _groupProblem(Object? g, Set<Object?> users) {
  if (g == null) return users.length > 2;
  if (!_keys(g, const {'members', 'title', 'version'})) return true;
  final title = (g as Map)['title'], version = g['version'], m = g['members'];
  if (title is! String || title.runes.length > maxTitle || !wellFormed(title)) return true;
  if (!_int(version) || version == 0 || m is! List) return true;
  if (m.length < 2 || m.length > maxGroup || !m.every((x) => _is(x, _id)) || !_rising(m)) return true;
  return users.any((u) => !m.contains(u));
}

/// Why a decoded, signature-checked envelope must not be shown, or null: `sender`, `header`, `not_for_me`,
/// `conversation`, `time` or `expired`. [pinnedFpr] is the key that verified the signature, from this phone's own
/// pins. Replays are checked by the caller; whether the conversation fits what this phone knows, in receive.dart.
String? checkReceived(Envelope env, {required String conv, required String msg, required String senderUser,
    required String senderDevice, required String pinnedFpr, required Party me, required int now}) {
  if (env.from != (user: senderUser, device: senderDevice, fpr: pinnedFpr)) return 'sender';
  if (env.conv != conv || env.msg != msg) return 'header';
  final mine = [for (final d in env.to) if (d.device == me.device) d];
  if (mine.length != 1 || mine.single != me) return 'not_for_me';
  if (env.group != null && !env.group!.members.contains(me.user)) return 'conversation';
  if (env.sent > now + maxFuture || env.sent < now - maxAge) return 'time';
  if (env.expiresAt != null && env.expiresAt! <= now) return 'expired';
  return null;
}
