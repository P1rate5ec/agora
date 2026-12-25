/// One device, open: what the screens talk to. Private keys and message text never leave this phone except inside an
/// encrypted message to accepted keys, or in a backup the member makes and locks with a passphrase.
library;

import 'package:flutter/foundation.dart';

import '../api/json_http.dart' show AgoraApiException;
import 'api.dart';
import 'backup.dart';
import 'base.dart';
import 'directory.dart';
import 'enroll.dart';
import 'errors.dart';
import 'groups.dart';
import 'kdf.dart' show KdfCost, kdfCost;
import 'models.dart';
import 'receive.dart';
import 'safety.dart';
import 'sending.dart';
import 'trust.dart';
import 'vault.dart';

/// One person as the screens show them.
typedef ContactView = ({
  String userId, String name, ContactStatus status,
  /// The devices messages go to now, those waiting for a decision, and those refused.
  List<Pin> devices, List<Pin> fresh, List<Pin> refused,
  String? alarm, bool wasVerified,
  /// To compare. With a change pending it covers the new keys, as the other person's screen does.
  String? safetyNumber,
});

/// How this phone sees one of the member's devices.
enum DeviceTrust { thisOne, trusted, fresh, refused, pending }

typedef DeviceRow = ({OwnDevice device, DeviceTrust trust});

class SecureDevice extends ChangeNotifier {
  SecureDevice(this.api, this.vault);

  final SecureApi api;
  final Vault vault;
  Future<SyncResult>? _syncing;
  bool _gone = false;

  VaultState get state => vault.state;
  String get userId => state.userId;

  /// Erased or signed out: the screens must let go of it.
  bool get isGone => _gone;

  void close() {
    _gone = true;
    vault.close();
    notifyListeners();
  }

  /// Runs something that changes the archive, then tells the screens. Errors come out as plain sentences.
  Future<T> _doing<T>(Future<T> Function() run) async {
    try {
      return await run();
    } on Object catch (e) {
      if (e is AgoraApiException && e.code == 'reauth_required') rethrow; // the screen asks to sign in again
      final err = toSecureError(e);
      final now = switch (err.code) { 'device_removed' => 'removed', 'device_pending' => 'pending', _ => null };
      if (now != null && !vault.isClosed && state.deviceState != now) await _set((s) => s.deviceState = now);
      throw err;
    } finally {
      if (!_gone) notifyListeners();
    }
  }
  Future<void> _set(void Function(VaultState s) change) => vault.commit((s) {
    change(s);
    return const Changes();
  });
  int get _now => DateTime.now().millisecondsSinceEpoch;

  // ---------------------------------------------------------------- conversations

  /// Newest first.
  List<Conversation> conversations() => state.conversations.values.toList()..sort((a, b) => b.updated - a.updated);
  Conversation? conversation(String thread) => state.conversations[thread];
  int get unread => state.conversations.values.fold(0, (n, c) => n + (c.muted ? 0 : c.unread));
  Future<({List<StoredMessage> items, bool more})> messages(String thread, {int limit = 50, int? before}) => vault.page(thread, limit, before: before);
  String name(String user) => state.nameOf(user);

  String title(Conversation c) => !c.group ? (c.members.first == userId ? 'Notes to yourself' : name(c.members.first))
    : c.title ?? (c.members.isEmpty ? 'New group' : listNames([for (final u in c.members) name(u)]));

  /// The conversation with one person: always the same one.
  Future<Conversation> openDirect(String user, String displayName) async {
    final thread = 'd:$user';
    await _doing(() => _set((s) {
      s.contact(user).name = displayName;
      if (s.conversations.containsKey(thread)) return;
      final conv = randomId();
      s.conversations[thread] = Conversation(thread: thread, conv: conv, group: false, members: [user], updated: _now);
      s.convs[conv] = thread;
    }));
    return state.conversations[thread]!;
  }

  Future<StoredMessage> send(String thread, String body, {int? ttl, bool skipMissing = false}) =>
    _doing(() => sendMessage(api, vault, thread, body, ttl: ttl, skipMissing: skipMissing));
  Future<StoredMessage> retry(StoredMessage m, {bool skipMissing = false}) => _doing(() => retryMessage(api, vault, m, skipMissing: skipMissing));

  /// Deletes one message from this phone.
  Future<void> forget(StoredMessage m) => _doing(() => vault.commit((s) {
    final c = s.conversations[m.thread];
    if (c?.preview != null && c!.preview!.at == m.received && c.preview!.from == m.fromUser) c.preview = null;
    return Changes(drop: [m.key]);
  }));
  Future<void> markRead(String thread) async {
    if ((state.conversations[thread]?.unread ?? 0) > 0) await _doing(() => _set((s) => s.conversations[thread]?.unread = 0));
  }
  Future<void> setTtl(String thread, int seconds) => _doing(() => _set((s) => s.conversations[thread]?.ttl = seconds));
  Future<void> setMuted(String thread, bool on) => _doing(() => _set((s) => s.conversations[thread]?.muted = on));

  /// Deletes the messages of a conversation from this phone. A group stays in the list until the member leaves it.
  Future<void> clear(String thread) => _doing(() async {
    final drop = await vault.threadKeys(thread);
    await vault.commit((s) {
      final c = s.conversations[thread];
      if (c != null && c.group && !c.left) {
        c..preview = null..unread = 0;
      } else {
        s.conversations.remove(thread);
        s.convs.removeWhere((_, t) => t == thread);
      }
      return Changes(drop: drop);
    });
  });

  /// Erases disappearing messages whose time is up.
  Future<int> purge({int? now}) async {
    if (vault.isClosed) return 0;
    final at = now ?? _now;
    bool stale(Conversation c) => c.preview?.expiresAt != null && c.preview!.expiresAt! <= at;
    final n = await vault.purge(at);
    final old = state.conversations.values.any(stale);
    if (old) {
      await _set((s) {
        for (final c in s.conversations.values) {
          if (stale(c)) c.preview = null;
        }
      });
    }
    if ((n > 0 || old) && !_gone) notifyListeners();
    return n;
  }

  // ---------------------------------------------------------------- mail

  /// Fetches what waits. Two calls at once are one.
  Future<SyncResult> sync() => _syncing ??= _doing(() async {
    final groups = await api.groups();
    await _set((s) => foldGroups(s, groups));
    final r = await receive(api, vault);
    if (state.deviceState != 'active') await _set((s) => s.deviceState = 'active');
    return r;
  }).whenComplete(() => _syncing = null);

  /// Waits for a running [sync] first, so the two never judge the same message twice.
  Future<Released> _release() async {
    try {
      await _syncing;
    } on Object { /* told by whoever started it */ }
    return _doing(() => releaseHeld(vault));
  }

  Future<List<HeldItem>> held() async => [for (final h in await vault.heldItems()) h.item];

  /// Accepts the one device that signed a message from someone Agora no longer lists for this member.
  Future<Released> trustHeldSender(String user, String fpr) async {
    final h = (await held()).where((x) => x.fromUser == user && x.fpr == fpr).firstOrNull;
    if (h == null) return (received: 0, rejected: 0);
    final d = ListedDevice.fromJson(h.device);
    await _set((s) {
      final c = s.contact(user);
      if (c.pins.any((p) => p.fpr == fpr)) return;
      c.pins.add(Pin(fpr: fpr, deviceId: d.deviceId, openpgpKey: d.openpgpKey, firstSeen: _now, state: PinState.retired));
    });
    return _release();
  }
  Future<void> discardHeld(String user) => _doing(() async {
    final keys = [for (final h in await vault.heldItems()) if (h.item.fromUser == user) h.key];
    await vault.commit((_) => Changes(unhold: keys, seen: {for (final k in keys) k: _now}));
  });

  // ---------------------------------------------------------------- people and trust

  Future<({List<Person> people, bool more})> people(String q) => _doing(() => api.people(q));

  /// Asks Agora for the current keys of the people in a conversation and notes any change.
  Future<void> check(Iterable<String> users, {String? thread}) {
    final c = thread == null ? null : state.conversations[thread];
    return _doing(() => refreshPeople(api, vault, users, conv: (c?.group ?? false) ? c!.conv : null));
  }

  ContactView contact(String user) {
    final c = state.contacts[user];
    final devices = trustedPins(c), fresh = freshPins(c), all = [...devices, ...fresh];
    return (userId: user, name: name(user), status: statusOf(c), devices: devices, fresh: fresh,
      refused: [for (final p in c?.pins ?? const <Pin>[]) if (p.state == PinState.refused) p],
      alarm: c?.alarm, wasVerified: c?.verified != null,
      safetyNumber: all.isEmpty || user == userId ? null : safetyNumber(userId,
        [for (final p in trustedPins(state.contacts[userId])) p.fpr], user, [for (final p in all) p.fpr]));
  }

  /// [shown]: the new fingerprints that were on the screen. [compared]: the member compared the safety number.
  Future<Released> accept(String user, List<String> shown, {required bool compared}) async {
    var ok = false;
    await _doing(() => _set((s) => ok = acceptKeys(s, user, shown, compared: compared, now: _now)));
    if (!ok) throw const SecureError('keys_changed', 'Their keys changed again, or need comparing first. Look at them once more.');
    return _release();
  }
  Future<void> refuse(String user, List<String> shown) => _doing(() => _set((s) => refuseKeys(s, user, shown)));
  Future<void> reconsiderRefused(String user) => _doing(() => _set((s) => reconsider(s, user)));

  /// Records the comparison of exactly these keys, or drops it with null.
  Future<void> verify(String user, List<String>? fprs) async {
    var ok = false;
    await _doing(() => _set((s) => ok = setVerified(s, user, fprs, _now)));
    if (!ok) throw const SecureError('keys_changed', 'Their keys changed while you were comparing. Compare the new number.');
  }

  /// Sends exactly these messages, readable, to Agora's staff. The member picked them.
  Future<void> report(String user, String reason, String note, List<StoredMessage> messages) => _doing(() => api.report(
    user: user, reason: reason, note: note, messages: [for (final m in messages)
      {'conv': state.conversations[m.thread]?.conv ?? '', 'msg': m.id, 'sent': m.sent,
        'body': m.body.length <= 20000 ? m.body : String.fromCharCodes(m.body.runes.take(9999))}]));

  // ---------------------------------------------------------------- groups

  /// Groups the member was invited to and has not answered.
  Future<List<SecureGroup>> invitations() async {
    final groups = await _doing(api.groups);
    await _doing(() => _set((s) => foldGroups(s, groups)));
    return [for (final g in groups) if (g.myState == 'invited') g];
  }
  Future<Conversation> startGroup(List<String> users, String title) async {
    final g = await _doing(() => api.createGroup(users.toSet().toList()));
    if (g.members.any((m) => m.userId != userId && !users.contains(m.userId))) {
      throw const SecureError('group_changed', 'Agora added someone you did not choose, so this group was not opened here.');
    }
    final t = String.fromCharCodes(title.trim().runes.take(80));
    await _doing(() => _set((s) {
      openGroup(s, g, users, t.isEmpty ? null : t);
      foldGroups(s, [g], all: false);
    }));
    return state.conversations[groupThread(g.conv)]!;
  }

  /// Joins after the member saw exactly the people in [seen].
  Future<Conversation> joinGroup(SecureGroup seen) async {
    final now = await _doing(() => api.groupAct('accept', seen.conv));
    await _doing(() => _set((s) {
      openGroup(s, now, [for (final m in seen.members) m.userId], null);
      foldGroups(s, [now], all: false);
    }));
    await _release();
    return state.conversations[groupThread(seen.conv)]!;
  }
  Future<void> declineGroup(String conv) => _doing(() => api.groupAct('decline', conv));
  Future<void> leaveGroup(String thread) => _doing(() async {
    await api.leaveGroup(state.conversations[thread]!.conv);
    await _set((s) => s.conversations[thread]?.left = true);
  });

  /// [action]: invite or remove (the person who started the group).
  Future<void> changeMember(String thread, String action, String user) => _doing(() async {
    final g = await api.groupMember(action, state.conversations[thread]!.conv, user);
    await _set((s) {
      foldGroups(s, [g], all: false);
      if (action == 'invite') acceptJoining(s, thread, [user]);
    });
  });
  Future<void> acceptMembers(String thread, List<String> shown) async {
    await _doing(() => _set((s) => acceptJoining(s, thread, shown)));
    await _release();
  }

  // ---------------------------------------------------------------- my devices

  /// All the member's devices, and whether this phone sends them copies. Notes changes of the active ones.
  Future<List<DeviceRow>> myDevices() => _doing(() async {
    final devices = await api.myDevices();
    await refreshPeople(api, vault, [userId]);
    final mine = devices.where((d) => d.deviceId == state.deviceId).firstOrNull;
    final now = mine?.state ?? 'removed';
    if (now != state.deviceState) await _set((s) => s.deviceState = now);
    return [for (final d in devices) (device: d, trust: _trustOf(d))];
  });
  DeviceTrust _trustOf(OwnDevice d) {
    if (d.deviceId == state.deviceId) return DeviceTrust.thisOne;
    if (d.state == 'pending') return DeviceTrust.pending;
    // By the key itself, not by the fingerprint Agora wrote next to it.
    final fpr = deviceFingerprint(d.suite, d.openpgpKey);
    final p = state.contacts[userId]?.pins.where((x) => x.fpr == fpr).firstOrNull;
    return switch (p?.state) { PinState.trusted => DeviceTrust.trusted, PinState.refused => DeviceTrust.refused, _ => DeviceTrust.fresh };
  }

  /// The fingerprint to compare on both screens, computed from the key.
  static String fingerprintShown(OwnDevice d) => deviceFingerprint(d.suite, d.openpgpKey) ?? '';

  /// After comparing the fingerprint on both screens. Signs for the member's contacts and gives that device copies.
  Future<void> approve(OwnDevice d) => _doing(() async {
    final fpr = fingerprintShown(d);
    if (fpr.isEmpty) throw const SecureError('bad_key', 'This device uses a kind of key the phone app cannot check. Approve it on the web.');
    final done = await approveDevice(api, vault, d.withFingerprint(fpr));
    if (deviceFingerprint(done.suite, done.openpgpKey) != fpr) {
      throw const SecureError('keys_changed', 'Your devices changed in the meantime. Look at the list again.');
    }
    await _set((s) {
      final c = s.contact(s.userId);
      c.pins.removeWhere((p) => p.fpr == fpr && p.state != PinState.trusted); // refused before: they decided anew
      if (!c.pins.any((p) => p.fpr == fpr)) {
        c.pins.add(Pin(fpr: fpr, deviceId: done.deviceId, openpgpKey: done.openpgpKey, firstSeen: _now, state: PinState.fresh));
      }
      acceptOwn(s, fpr);
    });
  });

  /// An active device of the member that this phone does not know yet, after comparing its fingerprint.
  Future<void> acceptOwnDevice(String fpr) async {
    var ok = false;
    await _doing(() => _set((s) => ok = acceptOwn(s, fpr)));
    if (!ok) throw const SecureError('keys_changed', 'Your devices changed in the meantime. Look at the list again.');
    await _release();
  }
  Future<void> revoke(String deviceId) => _doing(() async {
    await api.revoke(deviceId);
    await _set((s) {
      if (deviceId == s.deviceId) s.deviceState = 'removed';
      for (final p in s.contact(s.userId).pins) {
        if (p.deviceId == deviceId && p.state != PinState.refused) p.state = PinState.retired;
      }
    });
  });
  Future<void> rename(String deviceId, String name) => _doing(() => api.rename(deviceId, name));
  Future<OwnDevice> recover() => _doing(() => startRecovery(api, vault));
  Future<void> finishRecovery() => _doing(() async {
    await api.finishRecovery(state.deviceId);
    await _set((s) => s.deviceState = 'active');
  });

  Future<String> backup(String passphrase, {KdfCost cost = kdfCost}) => _doing(() => makeBackup(vault, passphrase, cost: cost));
  Future<void> backupSaved() => _doing(() => _set((s) => s.backupAt = _now));
}
