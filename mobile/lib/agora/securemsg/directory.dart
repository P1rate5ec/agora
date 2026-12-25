/// Asks Agora for people's current keys and checks the answer before trust.dart folds it into what is pinned:
/// fingerprints are computed here from the keys themselves, and the list of device changes must extend the one seen
/// before.
library;

import '../api/json_http.dart' show Json, integer, obj, objList, str, strOrNull;
import 'api.dart';
import 'base.dart';
import 'models.dart';
import 'openpgp/keys.dart';
import 'openpgp/message.dart' show checkStatement;
import 'trust.dart';
import 'vault.dart';

/// The fingerprint of a listed key, computed here; null when it is not a readable OpenPGP key.
String? deviceFingerprint(String suite, String? key) {
  if (suite != suiteOpenPgp || key == null) return null;
  try {
    return fingerprintOf(key);
  } on PgpError {
    return null;
  }
}

Future<bool> _usable(String key) async {
  try {
    (await PgpKey.read(key)).useAt(nowSeconds());
    return true;
  } on PgpError {
    return false;
  }
}

final _nonce = RegExp(r'^[A-Za-z0-9_-]{43}$');

/// `approved` entries carry a statement signed by the approving device. True only when that device is pinned here.
Future<bool> _endorsed(Json e, Contact? c) async {
  final by = strOrNull(e['by_fingerprint']) == null ? null : readable(c, str(e['by_fingerprint']));
  final said = e['statement'], sig = e['signature'];
  if (by?.openpgpKey == null || e['event'] != 'approved' || said is! String || sig is! String) return false;
  final nonce = said.split('|').last;
  if (!_nonce.hasMatch(nonce)) return false;
  final want = ['agora-securemsg/approve/v1', e['user_id'], e['by_device_id'], by!.fpr, e['device_id'], e['fingerprint'], nonce].join('|');
  return said == want && await checkStatement(utf8Bytes(said), sig, by.openpgpKey!);
}

class _Chain {
  _Chain(this.hist, {required bool fromStart}) : live = fromStart ? {} : null;

  final ({int seq, String head}) hist;
  bool ok = true, reset = false;
  final endorsed = <String>{};

  /// Followed from the first entry: the devices the history says are active. Null when only the rest was read.
  final Set<String>? live;
}

/// Fetches what changed since the last visit and checks that it continues the same chain, entry by entry.
Future<_Chain> _checkHistory(SecureApi api, String user, Contact? c, ({int seq, String head}) info, String? conv) async {
  final was = c?.hist ?? (seq: 0, head: '');
  final out = _Chain(info, fromStart: was.seq == 0);
  if (info.seq < was.seq || (info.seq == was.seq && info.head != was.head)) return out..ok = false;
  var (:seq, :head) = was;
  while (seq < info.seq) {
    final entries = await api.history(user, seq, conv);
    if (entries.isEmpty) return out..ok = false;
    for (final e in entries) {
      final hash = str(e['hash']);
      if (e['user_id'] != user || e['seq'] != seq + 1 || e['prev'] != head
          || hash != sha256Hex(utf8Bytes(canonicalText({...e}..remove('hash'))))) {
        return out..ok = false;
      }
      seq++;
      head = hash;
      final fpr = str(e['fingerprint']);
      if (e['event'] == 'reset') {
        out.reset = true;
        out.live?.clear();
      }
      e['event'] == 'removed' ? out.live?.remove(fpr) : out.live?.add(fpr);
      if (await _endorsed(e, c)) out.endorsed.add(fpr);
      if (seq == info.seq) break;
    }
  }
  return out..ok = head == info.head;
}

/// Looks people up, checks the answers and notes them in the archive. [conv]: the group that allows the question.
Future<void> refreshPeople(SecureApi api, Vault vault, Iterable<String> users, {String? conv}) async {
  final ids = users.toSet().toList();
  final found = <String, Seen>{};
  for (var i = 0; i < ids.length; i += 50) {
    final batch = ids.sublist(i, i + 50 > ids.length ? ids.length : i + 50);
    final dir = await api.bundles(batch, conv);
    for (final u in batch) {
      final info = obj(dir['info'])[u] == null ? null : obj(obj(dir['info'])[u]);
      final listed = [for (final d in objList(obj(dir['users'])[u])) ListedDevice.fromJson(d)];
      if (info == null && listed.isEmpty) continue;
      // One bad key of one device never stops the rest.
      final good = <ListedDevice>[], unusable = <String>[];
      for (final d in listed) {
        final fpr = deviceFingerprint(d.suite, d.openpgpKey);
        if (fpr == null || d.deviceId.isEmpty) continue;
        if (await _usable(d.openpgpKey!)) {
          good.add(d.withFingerprint(fpr));
        } else {
          unusable.add(fpr);
        }
      }
      final chain = info == null ? null : await _checkHistory(api, u, vault.state.contacts[u],
        (seq: integer(info['history_seq']), head: str(info['history_head'])), conv);
      // Seen from the start, the history must account for every listed device.
      final strays = chain?.live != null && good.any((d) => !chain!.live!.contains(d.fingerprint));
      found[u] = Seen(devices: good, unusable: unusable, hist: chain?.hist, endorsed: chain?.endorsed ?? {},
        reset: chain?.reset ?? false, broken: chain == null || !chain.ok || strays, name: strOrNull(info?['display_name']));
    }
  }
  await vault.commit((s) {
    final now = DateTime.now().millisecondsSinceEpoch;
    for (final MapEntry(key: u, value: seen) in found.entries) {
      // Another lookup may have moved on meanwhile: an older answer must not look like a rewritten history.
      final have = s.contact(u).hist;
      if (!seen.broken && have != null && seen.hist != null && seen.hist!.seq < have.seq) continue;
      noteDirectory(s, u, seen, now);
    }
    return const Changes();
  });
}
