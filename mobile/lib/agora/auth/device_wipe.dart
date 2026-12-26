import 'package:flutter/foundation.dart';
import 'package:flutter/painting.dart';

import 'package:drift/drift.dart' show Value;

import '../appearance.dart';
import '../../model/actions.dart' show logOutAccount;
import '../../model/binding.dart';
import '../../model/database.dart' show AccountsCompanion, AccountAlreadyExistsException;
import '../api/account_controls.dart' show SignOutResult;
import '../api/agora_models.dart' show ChatSession;
import '../../model/store.dart' show GlobalStore;
import '../../model/settings.dart' show IntGlobalSetting;
import '../chat/open_chat.dart' show openEngineConversation;
import '../crash_report.dart' show errorReportsKey;
import '../securemsg/vault.dart' show Vault;
import '../services.dart';
import '../vault/vault_files.dart';
import '../vault/vault_keys.dart';

/// The chat (Zulip) accounts stored on this phone.
abstract class ChatSessions {
  /// Logs out every chat account here: unregisters its push device on the chat server,
  /// removes its notifications, deletes its stored API key and cached data.
  Future<void> signOutAll();

  /// Whether this phone already holds a chat account (the member's, after [claimDeviceFor]); makes it
  /// the one the Chats tab opens.
  Future<bool> hasAccount();

  /// Told when the chat account on this phone went away by itself: its key stopped working (the member signed out
  /// everywhere on another device). Not told by [signOutAll].
  Listenable get lost;

  /// Stores the member's chat account from `POST /v1/chat/session` and makes it the one Chats opens.
  Future<void> add(ChatSession session);

  /// Opens one conversation (a `conversation_id` from Agora's API) in Chats, at [messageId] when given.
  /// False when it could not be opened; the Chats tab is then as far as we get.
  Future<bool> openConversation(String conversationId, {String? topic, int? messageId});
}

/// Zulip's own global store (drift database with the accounts and their API keys).
class ZulipChatSessions implements ChatSessions {
  final _lost = ValueNotifier(0);
  GlobalStore? _watched;

  /// Whether an account is expected on this phone: its disappearance is then news.
  bool _expected = false;

  @override
  Listenable get lost => _lost;

  void _expect(GlobalStore store) {
    _expected = true;
    // The Chats tab gets a new key by itself (chats_tab.dart); the member is not asked to do anything.
    store.reportsInvalidApiKey = false;
    if (identical(_watched, store)) return;
    _watched = store..addListener(_onStore);
  }

  void _onStore() {
    if (!_expected || _watched!.accounts.isNotEmpty) return;
    _expected = false;
    _lost.value++;
  }

  @override
  Future<bool> openConversation(String conversationId, {String? topic, int? messageId}) =>
    openEngineConversation(conversationId, topic: topic, messageId: messageId);

  @override
  Future<bool> hasAccount() async {
    final store = await ZulipBinding.instance.getGlobalStore();
    if (store.accounts.isEmpty) return false;
    if (store.lastVisitedAccount == null) await store.setLastVisitedAccount(store.accounts.first.id);
    _expect(store);
    return true;
  }

  @override
  Future<void> add(ChatSession session) async {
    final store = await ZulipBinding.instance.getGlobalStore();
    final settings = await store.fetchServerSettings(session.realmUrl);
    int id;
    try {
      id = await store.insertAccount(AccountsCompanion.insert(
        realmUrl: settings.realmUrl,
        realmName: Value(settings.realmName),
        realmIcon: Value(settings.realmIcon),
        email: session.email,
        apiKey: session.apiKey,
        userId: session.userId,
        zulipFeatureLevel: settings.zulipFeatureLevel,
        zulipVersion: settings.zulipVersion,
        zulipMergeBase: Value(settings.zulipMergeBase),
        possibleLegacyPushToken: const Value(false)));
    } on AccountAlreadyExistsException {
      // Same account stored before (e.g. its key was replaced on the server): refresh its key.
      final existing = store.accounts.firstWhere((a) =>
        a.realmUrl.origin == settings.realmUrl.origin && a.userId == session.userId);
      await store.updateAccount(existing.id,
        AccountsCompanion(email: Value(session.email), apiKey: Value(session.apiKey)));
      id = existing.id;
    }
    await store.setLastVisitedAccount(id);
    _expect(store);
  }

  @override
  Future<void> signOutAll() async {
    _expected = false;
    final store = await ZulipBinding.instance.getGlobalStore();
    for (final id in store.accountIds.toList()) {
      await logOutAccount(store, id);
    }
    await store.settings.setInt(IntGlobalSetting.lastVisitedAccountId, null);
  }
}

/// Secure-store key recording which member the data on this phone belongs to.
const deviceOwnerKey = 'agora.device.owner';

/// Signs the member out and removes what they left on this phone (audit N6), in this order:
/// 1. with [everywhere], asks the server to end every session first (`POST /v1/security/sign-out-everywhere`);
///    if that fails it throws and nothing is wiped, so the member is still signed in and can retry;
/// 2. push: unregisters the device and deletes the platform token;
/// 3. chat: logs out every chat account (API keys, cached data, chat push registration);
/// 4. feed: revokes and forgets the feed token;
/// 5. unencrypted copies that the phone's file screens left behind;
/// 6. secure storage: every key (remembered calls, app registrations, ...) except, unless [removeVaultKey],
///    the owner marker and that owner's vault seed: the vault private key is never backed up by the phone, so a
///    normal sign-out keeps it for the same member's next sign-in. It is deleted when a different member signs in
///    here ([claimDeviceFor]) or when the member ticks "remove my vault key" ([removeVaultKey]). The key of the
///    member's secure messages stays in the same way, unless [eraseSecureMessages];
/// 7. in-memory caches (images, enabled features);
/// 8. Agora sign-in tokens, last, which returns the app to the sign-in screen.
/// Steps 2-7 are best effort each: one failing never stops the others.
/// With [eraseSecureMessages], those go before everything else, while the server can still take this device off the
/// account: the keys and messages here are deleted whether it answers or not.
/// Returns what the server says it could and could not end (only with [everywhere]).
Future<SignOutResult?> signOutAndWipe(AgoraServices s, {bool everywhere = false, bool removeVaultKey = false,
    bool eraseSecureMessages = false}) async {
  if (eraseSecureMessages) {
    await _step('secure messages', () async {
      final owner = await s.store.read(deviceOwnerKey);
      await (owner == null ? s.secure.eraseAll() : s.secure.erase(owner, removeDevice: true));
    });
  }
  final result = everywhere ? await s.agora.signOutEverywhere() : null;
  await _step('links', s.links.clear);
  await _step('push', s.push.stop);
  await _step('chat', s.chat.signOutAll);
  await _step('feed', () async => s.mastodonTokens?.signOut());
  await _step('files', VaultFiles.instance.clear);
  await _step('store', () async {
    final owner = await s.store.read(deviceOwnerKey);
    if (owner != null) await migrateLegacyVaultSeed(s, owner);
    if (owner == null) await _step('secure messages', s.secure.eraseAll); // nobody's: never shown again
    final keep = {
      if (owner != null && !removeVaultKey) VaultKeys.keyFor(owner),
      if (owner != null && await s.store.read(Vault.keyName(owner)) != null) Vault.keyName(owner), // not there once erased
    };
    if (owner != null && keep.isNotEmpty) keep.add(deviceOwnerKey); // whose they are
    await wipeStore(s, keep: keep);
  });
  _clearMemory(s);
  await s.tokens.signOut();
  return result;
}

/// Called at every sign-in with the member's Agora user id, before anything is shown:
/// - the phone holds another member's data (owner marker set to someone else): wipe it, keeping only
///   [keep] (the new member's own sign-in tokens), then record the new owner;
/// - no owner marker (fresh install, or an app version from before the marker, audit review R1): record
///   the member as owner and keep everything, so an upgrade never wipes a returning member's vault seed,
///   chats or feed token;
/// - same member: nothing is touched.
/// A vault seed kept under the pre-owner key is moved under the owner's key.
Future<void> claimDeviceFor(AgoraServices s, String userId, {Set<String> keep = const {}}) async {
  final owner = await s.store.read(deviceOwnerKey);
  if (owner != null && owner != userId) {
    await _step('chat', s.chat.signOutAll);
    await _step('feed', () async => s.mastodonTokens?.signOut());
    await _step('secure messages', s.secure.eraseAll);
    await _step('files', VaultFiles.instance.clear);
    await _step('store', () => wipeStore(s, keep: keep));
    _clearMemory(s);
  }
  if (owner != userId) await s.store.write(deviceOwnerKey, userId);
  await migrateLegacyVaultSeed(s, userId);
}

/// After a sign-in inside the app (`signInAgain`, which forces the login form and so can switch members):
/// true when the same member came back. A different member is signed out at once, with the normal sign-out
/// wipe, which keeps the owner's vault seed under the owner's key ([signOutAndWipe]); the caller must abort
/// what it was doing. Unknown owner: nothing to compare, true.
Future<bool> confirmSameMember(AgoraServices s) async {
  final owner = await s.store.read(deviceOwnerKey);
  if (owner == null) return true;
  final me = await s.agora.me();
  if (me.userId == owner) return true;
  await signOutAndWipe(s);
  return false;
}

/// Moves a vault seed stored under the pre-owner key ([VaultKeys.key]) to [owner]'s key.
Future<void> migrateLegacyVaultSeed(AgoraServices s, String owner) async {
  final legacy = await s.store.read(VaultKeys.key);
  if (legacy == null) return;
  final scoped = VaultKeys.keyFor(owner);
  if (await s.store.read(scoped) == null) await s.store.write(scoped, legacy);
  await s.store.delete(VaultKeys.key);
}

Future<void> wipeStore(AgoraServices s, {Set<String> keep = const {}}) async {
  for (final k in await s.store.keys()) {
    // The look and the error-report switch are settings of this phone, not the member's data.
    if (keep.contains(k) || k == Appearance.storeKey || k == errorReportsKey) continue;
    await s.store.delete(k);
  }
}

void _clearMemory(AgoraServices s) {
  s.secure.close();
  s.launchFeatures.reset();
  s.avatars.clear();
  s.unread.clear();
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
