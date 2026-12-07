import 'package:flutter/foundation.dart';
import 'package:flutter/painting.dart';

import '../../model/actions.dart' show logOutAccount;
import '../../model/binding.dart';
import '../../model/settings.dart' show IntGlobalSetting;
import '../services.dart';

/// The chat (Zulip) accounts stored on this phone.
abstract class ChatSessions {
  /// Logs out every chat account here: unregisters its push device on the chat server,
  /// removes its notifications, deletes its stored API key and cached data.
  Future<void> signOutAll();
}

/// Zulip's own global store (drift database with the accounts and their API keys).
class ZulipChatSessions implements ChatSessions {
  @override
  Future<void> signOutAll() async {
    final store = await ZulipBinding.instance.getGlobalStore();
    for (final id in store.accountIds.toList()) {
      await logOutAccount(store, id);
    }
    await store.settings.setInt(IntGlobalSetting.lastVisitedAccountId, null);
  }
}

/// Secure-store key recording which member the data on this phone belongs to.
const deviceOwnerKey = 'agora.device.owner';

/// Removes everything the signed-in member left on this phone (audit N6), in this order:
/// 1. with [everywhere], ends every session on the server first (`POST /v1/security/sign-out-everywhere`);
///    if that fails it throws and nothing is wiped, so the member is still signed in and can retry;
/// 2. push: unregisters the device and deletes the platform token;
/// 3. chat: logs out every chat account (API keys, cached data, chat push registration);
/// 4. feed: revokes and forgets the feed token;
/// 5. secure storage: every key (vault seed, remembered calls, owner marker, app registrations);
/// 6. in-memory caches (images, enabled features);
/// 7. Agora sign-in tokens, last, which returns the app to the sign-in screen.
/// Steps 2-6 are best effort each: one failing never stops the others.
Future<void> signOutAndWipe(AgoraServices s, {bool everywhere = false}) async {
  if (everywhere) await s.agora.signOutEverywhere();
  await _step('push', s.push.stop);
  await _step('chat', s.chat.signOutAll);
  await _step('feed', () async => s.mastodonTokens?.signOut());
  await _step('store', () => wipeStore(s));
  _clearMemory(s);
  await s.tokens.signOut();
}

/// A different member signed in on a phone that still holds another member's data
/// (or data of unknown owner, e.g. from an app version before this check): wipe it,
/// keeping only the new member's own sign-in tokens, then record the new owner.
Future<void> claimDeviceFor(AgoraServices s, String userId, {Set<String> keep = const {}}) async {
  final owner = await s.store.read(deviceOwnerKey);
  if (owner == userId) return;
  final stale = (await s.store.keys()).difference({...keep, deviceOwnerKey});
  if (owner != null || stale.isNotEmpty) {
    await _step('chat', s.chat.signOutAll);
    await _step('feed', () async => s.mastodonTokens?.signOut());
    await _step('store', () => wipeStore(s, keep: keep));
    _clearMemory(s);
  }
  await s.store.write(deviceOwnerKey, userId);
}

Future<void> wipeStore(AgoraServices s, {Set<String> keep = const {}}) async {
  for (final k in await s.store.keys()) {
    if (!keep.contains(k)) await s.store.delete(k);
  }
}

void _clearMemory(AgoraServices s) {
  s.launchFeatures.reset();
  final images = PaintingBinding.instance.imageCache;
  images.clear();
  images.clearLiveImages();
}

Future<void> _step(String name, Future<void> Function() run) async {
  try {
    await run();
  } on Object catch (e) {
    debugPrint('Agora sign-out: $name step failed ($e)');
  }
}
