import 'dart:async';

import 'package:checks/checks.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:zulip/agora/chat/open_chat.dart';
import 'package:zulip/api/model/model.dart';
import 'package:zulip/model/narrow.dart';
import 'package:zulip/model/push_device.dart';
import 'package:zulip/notifications/receive.dart';
import 'package:zulip/widgets/app.dart';
import 'package:zulip/widgets/message_list.dart';
import 'package:zulip/widgets/page.dart';

import '../example_data.dart' as eg;
import '../model/binding.dart';
import '../test_navigation.dart';

/// Opening one conversation in the hosted chat app, against the real `ZulipApp`.
void main() {
  TestZulipBinding.ensureInitialized();
  MessageListPage.debugEnableMarkReadOnScroll = false;

  test('conversation ids: channel, topic, private chat (self is dropped), or nothing', () {
    check(narrowForConversation('42', selfUserId: 7)).equals(const ChannelNarrow(42));
    check(narrowForConversation('42', selfUserId: 7, topic: 'priors'))
      .equals(TopicNarrow(42, const TopicName('priors')));
    check(narrowForConversation('dm:7,9,12', selfUserId: 7))
      .equals(DmNarrow.withUsers([9, 12], selfUserId: 7));
    for (final bad in ['', 'dm:', 'dm:7,x', 'hello']) {
      check(narrowForConversation(bad, selfUserId: 7)).isNull();
    }
  });

  testWidgets('opens the chat at the message, once; the shell is told', (tester) async {
    addTearDown(testBinding.reset);
    addTearDown(NotificationService.debugReset);
    PushDeviceManager.debugAutoPause = true;
    addTearDown(() => PushDeviceManager.debugAutoPause = false);
    check(await openEngineConversation('42')).isFalse(); // no chat account on this phone yet

    await testBinding.globalStore.add(eg.selfAccount, eg.initialSnapshot());
    await testBinding.globalStore.setLastVisitedAccount(eg.selfAccount.id);
    final pushed = <Route<void>>[];
    final told = ChatOpenedObserver.opened.value;
    final transitions = TransitionDurationObserver();
    await tester.pumpWidget(ZulipApp(navigatorObservers: [transitions, ChatOpenedObserver(),
      TestNavigatorObserver()..onPushed = (route, _) => pushed.add(route)]));
    await tester.pump();
    pushed.clear();

    check(await openEngineConversation('nonsense')).isFalse();
    check(pushed).isEmpty();

    check(await openEngineConversation('dm:${eg.selfUser.userId},${eg.otherUser.userId}', messageId: 123)).isTrue();
    check(pushed).length.equals(1);
    final route = pushed.single as MaterialAccountWidgetRoute;
    check(route.accountId).equals(eg.selfAccount.id);
    final page = route.page as MessageListPage;
    check(page.initNarrow).equals(DmNarrow.withUser(eg.otherUser.userId, selfUserId: eg.selfUser.userId));
    check(page.initAnchorMessageId).equals(123);
    check(ChatOpenedObserver.opened.value).equals(told + 1);

    // The same chat again: the open copy is kept, not stacked.
    check(await openEngineConversation('dm:${eg.selfUser.userId},${eg.otherUser.userId}')).isTrue();
    check(pushed).length.equals(1);
    unawaited(ZulipApp.navigator.then((n) => n.pop()));
    await tester.pump();
    await transitions.pumpPastTransition(tester);
  });
}
