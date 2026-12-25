import 'dart:async';

import 'package:flutter/foundation.dart';

import 'api/agora_client.dart';

/// What waits behind the Chats and Alerts tabs, for the numbers on them. Asked again when a tab opens, when the app
/// comes back and when a push arrives; an answer that fails leaves the last numbers alone.
class Unread extends ChangeNotifier {
  Unread(this._agora);

  final AgoraClient _agora;
  int chats = 0, alerts = 0;
  int _run = 0;

  Future<void> refresh() async {
    final run = ++_run;
    Future<int?> ask(Future<int> Function() f) => f().then<int?>((n) => n, onError: (Object _) => null);
    final (c, a) = await (ask(_agora.unreadChats), ask(_agora.unreadCount)).wait;
    if (run != _run) return; // A newer question is out, or the member signed out.
    if ((c ?? chats) == chats && (a ?? alerts) == alerts) return;
    chats = c ?? chats;
    alerts = a ?? alerts;
    notifyListeners();
  }

  /// Sign-out: the next member starts from nothing.
  void clear() {
    _run++;
    chats = alerts = 0;
    notifyListeners();
  }
}
