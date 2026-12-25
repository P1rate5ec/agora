// AGORA: this file is Agora's, not upstream's. It is the one seam between the chat app and the app that hosts it.
import 'package:flutter/widgets.dart';

import '../api/model/model.dart';

/// What the app around the chat app offers to its screens (Agora: `lib/agora/chat/chat_host.dart`).
abstract class ChatHostActions {
  /// Title of the chat home; its three lists are tabs under it.
  String get homeTitle;

  void reportMessage(Message message);

  /// [channelId] is where the person was met, when it was in a channel.
  void reportPerson({required int userId, required String name, int? channelId});

  void blockPerson({required int userId, required String name, int? channelId});

  /// The host's own About page, in place of the chat app's.
  void openAbout();
}

/// Put above `ZulipApp` when another app hosts it. The chat home then has no bottom bar of its own (the host's bar is
/// the only one), and people can be reported and blocked from messages and profiles. Without it nothing changes.
class ChatHost extends InheritedWidget {
  const ChatHost({super.key, required this.actions, required super.child});

  final ChatHostActions actions;

  static ChatHostActions? maybeOf(BuildContext context) =>
    context.dependOnInheritedWidgetOfExactType<ChatHost>()?.actions;

  @override
  bool updateShouldNotify(ChatHost oldWidget) => !identical(actions, oldWidget.actions);
}
