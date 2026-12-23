import 'package:checks/checks.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:zulip/agora/api/agora_models.dart';
import 'package:zulip/agora/auth/device_wipe.dart';
import 'package:zulip/model/settings.dart';
import 'package:zulip/notifications/receive.dart';

import '../example_data.dart' as eg;
import '../fake_async.dart';
import '../model/binding.dart';
import '../model/test_store.dart';

/// Audit N6: Agora sign-out logs out every chat account stored by Zulip's global store.
void main() {
  TestZulipBinding.ensureInitialized();

  test('ZulipChatSessions.signOutAll removes every chat account and the last-visited one',
      () => awaitFakeAsync((async) async {
    addTearDown(testBinding.reset);
    addTearDown(NotificationService.debugReset);
    NotificationService.instance.token = ValueNotifier('fcm-1');
    final global = testBinding.globalStore;
    await global.add(eg.selfAccount, eg.initialSnapshot());
    await global.add(eg.otherAccount, eg.initialSnapshot());
    await global.setLastVisitedAccount(eg.otherAccount.id);
    check(global.accountIds.length).equals(2);

    final future = ZulipChatSessions().signOutAll();
    async.elapse(TestGlobalStore.removeAccountDuration * 3);
    await future;

    check(global.accountIds).isEmpty();
    check(global.lastVisitedAccount).isNull();
    check(global.settings.getInt(IntGlobalSetting.lastVisitedAccountId)).isNull();
  }));

  test('ZulipChatSessions.add stores the member\'s chat account and opens it', () async {
    addTearDown(testBinding.reset);
    final global = testBinding.globalStore;
    final settings = eg.serverSettings();
    global.useCachedApiConnections = true;
    global.apiConnection(realmUrl: settings.realmUrl, zulipFeatureLevel: null)
      .prepare(json: settings.toJson());
    check(await ZulipChatSessions().hasAccount()).isFalse();

    await ZulipChatSessions().add(ChatSession(realmUrl: settings.realmUrl,
      email: 'user7@chat.test', userId: 7, apiKey: 'KEY'));

    final account = global.accounts.single;
    check(account.realmUrl).equals(settings.realmUrl);
    check(account.userId).equals(7);
    check(account.email).equals('user7@chat.test');
    check(account.apiKey).equals('KEY');
    check(global.lastVisitedAccount?.id).equals(account.id);
    check(await ZulipChatSessions().hasAccount()).isTrue();
  });

  test('ZulipChatSessions.add refreshes the key of an account already on the phone', () async {
    addTearDown(testBinding.reset);
    final global = testBinding.globalStore;
    await global.add(eg.selfAccount, eg.initialSnapshot());
    final settings = eg.serverSettings(realmUrl: eg.selfAccount.realmUrl);
    global.useCachedApiConnections = true;
    global.apiConnection(realmUrl: settings.realmUrl, zulipFeatureLevel: null)
      .prepare(json: settings.toJson());

    await ZulipChatSessions().add(ChatSession(realmUrl: settings.realmUrl,
      email: eg.selfAccount.email, userId: eg.selfAccount.userId, apiKey: 'NEWKEY'));

    check(global.accounts.single.apiKey).equals('NEWKEY');
    check(global.lastVisitedAccount?.id).equals(eg.selfAccount.id);
  });

  test('an account that goes away by itself is reported, a sign-out is not', () => awaitFakeAsync((async) async {
    addTearDown(testBinding.reset);
    addTearDown(NotificationService.debugReset);
    NotificationService.instance.token = ValueNotifier('fcm-1');
    final global = testBinding.globalStore;
    await global.add(eg.selfAccount, eg.initialSnapshot());
    final chat = ZulipChatSessions();
    var lost = 0;
    chat.lost.addListener(() => lost++);
    check(await chat.hasAccount()).isTrue();
    check(global.reportsInvalidApiKey).isFalse();
    await global.removeAccount(eg.selfAccount.id);
    check(lost).equals(1);

    await global.add(eg.otherAccount, eg.initialSnapshot());
    check(await chat.hasAccount()).isTrue();
    final out = chat.signOutAll();
    async.elapse(TestGlobalStore.removeAccountDuration * 3);
    await out;
    check(lost).equals(1);
  }));

  test('hasAccount picks the stored account when none was opened last', () async {
    addTearDown(testBinding.reset);
    final global = testBinding.globalStore;
    await global.add(eg.selfAccount, eg.initialSnapshot());
    await global.settings.setInt(IntGlobalSetting.lastVisitedAccountId, null);
    check(global.lastVisitedAccount).isNull();
    check(await ZulipChatSessions().hasAccount()).isTrue();
    check(global.lastVisitedAccount?.id).equals(eg.selfAccount.id);
  });
}
