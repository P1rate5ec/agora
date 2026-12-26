/// Brings in what waits on Agora. Order matters: check, store durably, only then tell Agora to delete its copy.
/// - Signed by an accepted key and valid in every respect: stored in its conversation.
/// - From a key or person not accepted yet: kept aside here, still encrypted, until the member decides.
/// - Broken, forged, replayed or already over: never shown. The member is told how many, and who they claimed to be from.
/// - Anything uncertain (network, no room): left on Agora and tried again next time.
library;

import '../api/json_http.dart' show Json, obj, str, strOrNull;
import 'api.dart';
import 'base.dart';
import 'directory.dart';
import 'envelope.dart';
import 'models.dart';
import 'trust.dart';
import 'vault.dart';
import 'wire.dart';

class SyncResult {
  int received = 0, held = 0;

  /// Claimed sender -> how many messages failed the checks and were deleted unread.
  final Map<String, int> rejected = {};

  /// Left on Agora: this phone already keeps too many aside from that person.
  int waiting = 0;
}

const _maxHeldPerPerson = 100, _maxHeldBytes = 20000000, _maxPages = 40;

sealed class _Verdict {
  const _Verdict(this.key);
  final String? key;
}
class _Open extends _Verdict {
  const _Open(super.key, this.env, this.fpr);
  final Envelope env;
  final String fpr;
}
class _Hold extends _Verdict {
  const _Hold(super.key, this.reason, this.fpr);
  final String reason, fpr;
}
class _Drop extends _Verdict {
  const _Drop(super.key, {required this.bad});
  final bool bad;
}

/// What to do with one item, judged only by what this phone has pinned. [now]: the time for the freshness check.
Future<_Verdict> _judge(Vault vault, Json item, int now) async {
  final s = vault.state;
  final header = obj(item['header']), from = item['sender_user_id'], msg = header['msg'];
  if (msg is! String || header['conv'] is! String || from is! String) return const _Drop(null, bad: true);
  final key = await vault.messageKey(from, msg);
  if (vault.hasSeen(key)) return _Drop(key, bad: false);
  final device = obj(item['sender_device']);
  final fpr = deviceFingerprint(str(device['suite']), strOrNull(device['openpgp_key']));
  if (fpr == null) return const _Drop(null, bad: true);
  final contact = s.contacts[from], pin = readable(contact, fpr);
  if (pin == null) {
    final p = contact?.pins.where((x) => x.fpr == fpr).firstOrNull;
    return _Hold(key, p == null ? 'unknown_sender' : p.state == PinState.refused ? 'refused_key' : 'new_key', fpr);
  }
  try {
    final (env, refusal) = await openItem(s, await vault.me, item, pin, now);
    if (refusal == 'expired') return _Drop(key, bad: false);
    return refusal != null ? const _Drop(null, bad: true) : _Open(key, env, fpr);
  } on PgpError {
    return const _Drop(null, bad: true);
  } on BadMessage {
    return const _Drop(null, bad: true);
  }
}

void touchPreview(Conversation c, StoredMessage m) {
  if (m.received > c.updated) c.updated = m.received;
  final text = m.body.trim().replaceAll(RegExp(r'\s+'), ' ');
  final short = text.runes.length > 120 ? String.fromCharCodes(text.runes.take(120)) : text;
  c.preview = (text: short, from: m.fromUser, at: m.received, expiresAt: m.expiresAt);
}

/// Puts an opened message in its conversation, or says why it does not fit there: `group` (keep it aside) or `bad`.
(StoredMessage?, String?) _place(VaultState s, Envelope env, String fpr, int now) {
  final me = s.userId;
  Conversation? c;
  final known = s.convs[env.conv];
  if (env.group case final GroupInfo g) {
    c = s.conversations[known ?? ''];
    if (known != null && !(c?.group ?? false)) return (null, 'bad');
    if (c == null || c.left) return (null, 'group');
    if (env.from.user != me && !c.members.contains(env.from.user)) return (null, 'group');
    if (c.title == null && g.title.trim().isNotEmpty) c.title = g.title.trim();
    c.joining = [...c.joining, for (final u in g.members) if (u != me && !c.members.contains(u) && !c.joining.contains(u)) u];
  } else {
    final other = {env.from.user, for (final d in env.to) d.user}.where((u) => u != me).firstOrNull ?? me;
    final thread = 'd:$other';
    if (known != null && known != thread) return (null, 'bad');
    c = s.conversations[thread] ??= Conversation(thread: thread, conv: env.conv, group: false, members: [other]);
    s.convs[env.conv] = thread;
  }
  final outgoing = env.from.user == me;
  final m = StoredMessage(id: env.msg, thread: c.thread, fromUser: env.from.user, body: env.body,
    sent: env.sent < now ? env.sent : now, received: now, outgoing: outgoing, expiresAt: env.expiresAt, fpr: fpr,
    verified: outgoing || (s.contact(env.from.user).verified?.fprs.contains(fpr) ?? false), status: outgoing ? 'sent' : null);
  touchPreview(c, m);
  if (!outgoing) c.unread++;
  return (m, null);
}

int _size(Json item) => str(item['ciphertext']).length + 2000;

Future<SyncResult> receive(SecureApi api, Vault vault) async {
  final out = SyncResult();
  final device = vault.state.deviceId;
  final asked = <String>{};
  final heldCount = <String, int>{};
  var heldBytes = 0;
  for (final h in await vault.heldItems()) {
    heldCount[h.item.fromUser] = (heldCount[h.item.fromUser] ?? 0) + 1;
    heldBytes += _size(h.item.item);
  }
  String? after;
  for (var page = 0; page < _maxPages; page++) {
    final (:items, :next) = await api.fetch(device, after);
    // Current keys of everyone in this page, once per run. In a group the conversation is what allows the question.
    final direct = <String>{};
    final inGroup = <String, Set<String>>{};
    for (final i in items) {
      final from = str(i['sender_user_id']);
      if (from.isEmpty || !asked.add(from)) continue;
      final c = vault.state.conversations[vault.state.convs[str(obj(i['header'])['conv'])] ?? ''];
      (c != null && c.group ? inGroup[c.conv] ??= {} : direct).add(from);
    }
    if (direct.isNotEmpty) await refreshPeople(api, vault, direct);
    for (final g in inGroup.entries) {
      await refreshPeople(api, vault, g.value, conv: g.key);
    }
    final now = DateTime.now().millisecondsSinceEpoch;
    final verdicts = <(Json, _Verdict)>[];
    final inPage = <String>{};
    for (final item in items) {
      var v = await _judge(vault, item, now);
      if (v.key != null && !inPage.add(v.key!) && v is! _Drop) v = _Drop(v.key, bad: false);
      verdicts.add((item, v));
    }
    final done = <String>[];
    await vault.commit((s) {
      final put = <StoredMessage>[], seen = <String, int>{}, hold = <String, HeldItem>{};
      void refuse(Json item) {
        final u = str(item['sender_user_id']);
        out.rejected[u] = (out.rejected[u] ?? 0) + 1;
        done.add(str(item['delivery_id']));
      }
      void keep(Json item, String key, String reason, String fpr) {
        final u = str(item['sender_user_id']);
        if ((heldCount[u] ?? 0) >= _maxHeldPerPerson || heldBytes + _size(item) > _maxHeldBytes) {
          out.waiting++;
          return;
        }
        heldCount[u] = (heldCount[u] ?? 0) + 1;
        heldBytes += _size(item);
        // The fingerprint kept (and shown) is the one computed here from the key itself.
        hold[key] = HeldItem(item: {...item, 'sender_device': {...obj(item['sender_device']), 'fingerprint': fpr}},
          fromUser: u, reason: reason, at: now, thread: s.convs[str(obj(item['header'])['conv'])]);
        out.held++;
        done.add(str(item['delivery_id']));
      }
      for (final (item, v) in verdicts) {
        switch (v) {
          case _Drop(bad: true):
            refuse(item);
          case _Drop(:final key):
            if (key != null) seen[key] = now;
            done.add(str(item['delivery_id']));
          case _Hold(:final key, :final reason, :final fpr):
            keep(item, key!, reason, fpr);
          case _Open(:final key, :final env, :final fpr):
            final (m, no) = _place(s, env, fpr, now);
            if (no == 'bad') {
              refuse(item);
            } else if (m == null) {
              keep(item, key!, no!, fpr);
            } else {
              put.add(m);
              seen[key!] = now;
              out.received++;
              done.add(str(item['delivery_id']));
            }
        }
      }
      return Changes(put: put, seen: seen, hold: hold);
    });
    if (done.isNotEmpty) await api.ack(device, done);
    after = next;
    if (next == null) break;
  }
  return out;
}

typedef Released = ({int received, int rejected});

/// After the member decided (accepted keys, a group, a person): judges what was kept aside again. The freshness check
/// uses the time each message arrived here, so waiting for a decision does not make it too old.
Future<Released> releaseHeld(Vault vault) async {
  var received = 0, rejected = 0;
  final now = DateTime.now().millisecondsSinceEpoch;
  for (final (:key, item: h) in await vault.heldItems()) {
    final v = await _judge(vault, h.item, h.at);
    if (v is _Hold) continue;
    var got = '';
    await vault.commit((s) {
      if (v is _Drop) {
        if (v.bad) got = 'bad';
        return Changes(unhold: [key], seen: v.key == null ? const {} : {v.key!: now});
      }
      final open = v as _Open;
      if (open.env.expiresAt != null && open.env.expiresAt! <= now) return Changes(unhold: [key], seen: {key: now});
      final (m, no) = _place(s, open.env, open.fpr, now);
      if (no == 'bad') {
        got = 'bad';
        return Changes(unhold: [key]);
      }
      if (m == null) return const Changes();
      got = 'in';
      return Changes(put: [m], seen: {key: now}, unhold: [key]);
    });
    if (got == 'in') received++;
    if (got == 'bad') rejected++;
  }
  return (received: received, rejected: rejected);
}
