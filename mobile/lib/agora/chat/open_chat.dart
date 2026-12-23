import 'dart:async';

import 'package:flutter/widgets.dart';

import '../../model/binding.dart';
import '../../model/narrow.dart';
import '../../api/model/model.dart' show TopicName;
import '../../api/route/messages.dart' show NumericAnchor;
import '../../widgets/app.dart';
import '../../widgets/home.dart';
import '../../widgets/message_list.dart';
import '../../widgets/page.dart';

/// What an Agora conversation id means to the chat engine (`services/agora/modules/bridge`): a channel's number,
/// or `dm:<ids>` with every member of a private chat. Null when it is neither.
Narrow? narrowForConversation(String conversationId, {required int selfUserId, String? topic}) {
  final id = conversationId.trim();
  if (id.startsWith('dm:')) {
    final ids = [for (final p in id.substring(3).split(',')) int.tryParse(p.trim())];
    if (ids.isEmpty || ids.contains(null)) return null;
    return DmNarrow.withUsers(ids.nonNulls.toList(), selfUserId: selfUserId);
  }
  final channel = int.tryParse(id);
  if (channel == null) return null;
  final t = topic?.trim() ?? '';
  return t.isEmpty ? ChannelNarrow(channel) : TopicNarrow(channel, TopicName(t));
}

/// Opens one conversation in the hosted chat app, at [messageId] when given. False when the id is not a
/// conversation, or no chat account is on this phone yet; the Chats tab then shows what it can.
///
/// Follows the engine app's own handling of a tapped message (`lib/notifications/open.dart`): an open copy of the
/// same conversation is reused, never stacked.
Future<bool> openEngineConversation(String conversationId, {String? topic, int? messageId}) async {
  final store = await ZulipBinding.instance.getGlobalStore();
  final account = store.lastVisitedAccount ?? store.accounts.firstOrNull;
  if (account == null) return false;
  final narrow = narrowForConversation(conversationId, selfUserId: account.userId, topic: topic);
  if (narrow == null) return false;
  final NavigatorState navigator;
  try {
    // The chat app may still be starting (a push that launched the app).
    navigator = await ZulipApp.navigator.timeout(const Duration(seconds: 20));
  } on TimeoutException {
    return false;
  }
  if (!navigator.mounted) return false;
  final stack = ZulipApp.navigationStack;
  final current = stack?.currentPageRoute;
  if (current is MaterialAccountWidgetRoute && current.accountId == account.id && current.page is MessageListPage
      && switch (MessageListPage.currentNarrow(current)) {
        final TopicNarrow n => n.isSameAs(narrow),
        final Narrow n => n == narrow,
      }) {
    navigator.popUntil((route) => route is PageRoute);
    if (messageId != null) MessageListPage.stateOfRoute(current)?.refresh(NumericAnchor(messageId));
    return true;
  }
  if (stack?.currentAccountId != account.id) HomePage.navigate(navigator.context, accountId: account.id);
  unawaited(navigator.push(MessageListPage.buildRoute(accountId: account.id, narrow: narrow,
    initAnchorMessageId: messageId)));
  return true;
}

/// Tells the shell when the chat app opened a conversation, so that a tapped chat notification (handled inside
/// the hosted app) is not left behind another tab.
class ChatOpenedObserver extends NavigatorObserver {
  static final ValueNotifier<int> opened = ValueNotifier(0);

  @override
  void didPush(Route<dynamic> route, Route<dynamic>? previousRoute) {
    if (route is WidgetRoute && route.page is MessageListPage) opened.value++;
  }
}
