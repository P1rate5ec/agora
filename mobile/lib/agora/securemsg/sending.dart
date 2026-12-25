/// Sends one message. Who gets a copy is decided from the keys pinned on this phone, never from the server's list: the
/// people in the conversation with accepted keys, and the member's own other devices they approved here. The encrypted
/// message is saved before it leaves, so after a lost connection the very same message is offered again and Agora
/// recognises it instead of delivering it twice.
library;

import '../api/json_http.dart' show AgoraApiException, Json, objList, str;
import 'api.dart';
import 'base.dart';
import 'directory.dart';
import 'envelope.dart';
import 'errors.dart';
import 'groups.dart';
import 'models.dart';
import 'receive.dart' show touchPreview;
import 'trust.dart';
import 'vault.dart';
import 'wire.dart';

class _Plan {
  _Plan(this.conv, this.targets, this.missed, this.group);

  final Conversation conv;
  final List<({Pin pin, String user})> targets;
  final List<String> missed;
  final SecureGroup? group;
}

Future<_Plan> _plan(SecureApi api, Vault vault, String thread, {required bool skipMissing}) async {
  final c0 = vault.state.conversations[thread];
  if (c0 == null) throw const SecureError('group_changed', 'This conversation is no longer here.');
  if (vault.state.deviceState == 'removed') {
    throw const SecureError('device_removed', 'This phone was removed from your account, so it cannot send. Set it up again to continue.');
  }
  final me = vault.state.userId;
  SecureGroup? group;
  if (c0.group) {
    final groups = await api.groups();
    await vault.commit((s) {
      foldGroups(s, groups);
      return const Changes();
    });
    group = groups.where((g) => g.conv == c0.conv).firstOrNull;
    final c = vault.state.conversations[thread];
    if (group == null || c == null || c.left) throw const SecureError('group_changed', 'You are not in this group any more.');
    if (c.joining.isNotEmpty) throw const SecureError('group_changed', 'The people in this group changed. Review that first; nothing was sent.');
    if (c.members.isEmpty) throw const SecureError('group_too_small', 'Nobody else is in this group.');
  }
  final notes = !c0.group && c0.members.first == me;
  await refreshPeople(api, vault, notes ? [me] : [...c0.members, me], conv: group == null ? null : c0.conv);
  final s = vault.state;
  final conv = s.conversations[thread]!;
  String names(List<String> users) => listNames([for (final u in users) s.contacts[u]?.name ?? 'This person']);
  // Invited people who have not accepted cannot get mail yet: Agora would refuse it.
  final waiting = {for (final m in group?.members ?? const <GroupPerson>[]) if (!m.joined || !m.reachable) m.userId};
  final people = notes ? const <String>[] : [for (final u in conv.members) if (!waiting.contains(u)) u];
  final changed = [for (final u in people) if (statusOf(s.contacts[u]) == ContactStatus.changed) u];
  if (changed.isNotEmpty) {
    throw SecureError('keys_changed', 'Not sent. ${names(changed)} ${changed.length == 1 ? 'has' : 'have'} new or changed keys. '
      'Review them first.', users: changed);
  }
  final without = [for (final u in people) if (sendablePins(s.contacts[u]).isEmpty) u];
  if (!notes && without.length == people.length) {
    if (conv.group) {
      throw SecureError('no_devices', people.isEmpty ? 'Nobody else has joined this group yet.'
        : 'Nobody in this group can receive secure messages yet.', users: without);
    }
    final known = s.contacts[without.first]?.pins.isNotEmpty ?? false;
    throw SecureError('no_devices', known
      ? '${names(without)} has no device that can receive secure messages right now. Ask them to open Secure messages.'
      : '${names(without)} has not set up secure messages yet, or you can no longer write to each other.', users: without);
  }
  if (without.isNotEmpty && !skipMissing) {
    throw SecureError('no_devices', '${names(without)} cannot receive secure messages at the moment.', users: without);
  }
  final taken = <String>{};
  final targets = [for (final u in [...people, me]) for (final p in sendablePins(s.contacts[u]))
    if (p.deviceId != s.deviceId && p.fpr != s.fpr && taken.add(p.deviceId)) (pin: p, user: u)];
  if (targets.isEmpty) throw const SecureError('no_devices', 'You have no other device yet. Notes to yourself need a second device.');
  return _Plan(conv, targets, [...without, for (final u in conv.members) if (waiting.contains(u)) u], group);
}

String _checkBody(String body) {
  final text = body.trimRight();
  if (text.trim().isEmpty) throw const SecureError('empty', 'Write a message first.');
  final clean = wellFormed(text) ? text : String.fromCharCodes([for (final r in text.runes) r >= 0xD800 && r <= 0xDFFF ? 0xFFFD : r]);
  if (utf8Bytes(clean).length > maxBodyBytes) throw const SecureError('too_long', 'This message is too long. Split it into parts.');
  return clean;
}

/// [skipMissing]: in a group, go ahead although some members cannot get it yet. The result says how it went; what
/// could not even be tried (changed keys, nobody to send to) is thrown.
Future<StoredMessage> sendMessage(SecureApi api, Vault vault, String thread, String body, {int? ttl, bool skipMissing = false}) async {
  final text = _checkBody(body);
  final p = await _plan(api, vault, thread, skipMissing: skipMissing);
  final s = vault.state;
  final sent = DateTime.now().millisecondsSinceEpoch;
  final lasts = ttl ?? p.conv.ttl;
  final Envelope env;
  final Json wire;
  try {
    env = Envelope.build(conv: p.conv.conv, msg: randomId(), from: (user: s.userId, device: s.deviceId, fpr: s.fpr),
      to: [for (final t in p.targets) (user: t.user, device: t.pin.deviceId, fpr: t.pin.fpr)],
      sent: sent, expiresAt: lasts > 0 ? sent + lasts * 1000 : null,
      group: p.group == null ? null : (title: p.conv.title ?? '', members: [s.userId, ...p.conv.members], version: p.group!.version), body: text);
    wire = await encryptEnvelope(s, await vault.me, env, [for (final t in p.targets) t.pin]);
  } on BadMessage {
    throw const SecureError('server', 'This message could not be prepared. Check the date and time of this phone, then try again.');
  }
  final m = StoredMessage(id: env.msg, thread: thread, fromUser: s.userId, body: text, sent: sent, received: sent, outgoing: true,
    expiresAt: env.expiresAt, fpr: s.fpr, verified: true, status: 'sending', wire: wire, missed: p.missed);
  final key = await vault.messageKey(s.userId, env.msg);
  await vault.commit((st) {
    final c = st.conversations[thread];
    if (c != null) touchPreview(c, m);
    return Changes(put: [m], seen: {key: sent});
  });
  return _deliver(api, vault, m, wire);
}

Future<StoredMessage> _deliver(SecureApi api, Vault vault, StoredMessage m, Json wire) async {
  StoredMessage done;
  try {
    final r = await api.send(wire);
    final full = {for (final x in objList(r['skipped'])) str(x['device_id'])};
    final to = {for (final d in objList(wire['deliveries'])) str(d['device_id'])};
    // Someone missed it only if none of their devices got it.
    final missed = {...m.missed, for (final c in vault.state.contacts.entries)
      if (c.key != vault.state.userId)
        if ([for (final p in c.value.pins) if (to.contains(p.deviceId)) p.deviceId] case final mine
          when mine.isNotEmpty && mine.every(full.contains)) c.key};
    done = m.delivered(status: 'sent', serverExpiresAt: str(r['expires_at']), missed: missed.toList());
  } on Object catch (e) {
    done = m.delivered(status: 'failed', error: secureProblem(e), wire: isTemporary(e) ? wire : null);
  }
  // The conversation may have been deleted while this was on its way: do not bring the message back.
  await vault.commit((s) => s.conversations.containsKey(m.thread) ? Changes(put: [done]) : const Changes());
  return done;
}

/// Offers a failed message again. With nothing changed it is the very same encrypted message; otherwise it is written
/// anew for the keys accepted now, and the failed copy goes away.
Future<StoredMessage> retryMessage(SecureApi api, Vault vault, StoredMessage m, {bool skipMissing = false}) async {
  final now = DateTime.now().millisecondsSinceEpoch;
  if (m.expiresAt != null && m.expiresAt! <= now) throw const SecureError('empty', 'This message has already disappeared.');
  if (m.wire case final Json wire) {
    final p = await _plan(api, vault, m.thread, skipMissing: true);
    final to = {for (final t in p.targets) t.pin.deviceId};
    final was = [for (final d in objList(wire['deliveries'])) str(d['device_id'])];
    if (was.length == to.length && was.every(to.contains) && now - m.sent < 86400000) {
      return _deliver(api, vault, m.delivered(status: 'sending'), wire);
    }
  }
  final ttl = m.expiresAt == null ? 0 : ((m.expiresAt! - m.sent) / 1000).round().clamp(60, 366 * 86400);
  final out = await sendMessage(api, vault, m.thread, m.body, ttl: ttl, skipMissing: skipMissing);
  await vault.commit((_) => Changes(drop: [m.key]));
  return out;
}

/// Refused by the server with this code?
bool refusedWith(Object e, Set<String> codes) => e is AgoraApiException && codes.contains(e.code);
