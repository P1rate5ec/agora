import 'dart:convert';
import 'dart:io' show Directory;

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:zulip/agora/api/agora_client.dart';
import 'package:zulip/agora/api/agora_models.dart' show ChatSession;
import 'package:zulip/agora/api/json_http.dart';
import 'package:zulip/agora/api/mastodon.dart';
import 'package:zulip/agora/auth/device_wipe.dart';
import 'package:zulip/agora/auth/token_provider.dart';
import 'package:zulip/agora/auth/token_store.dart';
import 'package:zulip/agora/push/push.dart';
import 'package:zulip/agora/securemsg/session.dart' show SecureMessages;
import 'package:zulip/agora/services.dart';

/// Records requests and answers from a route table: "METHOD /path" -> JSON.
class FakeBackend {
  final List<http.Request> requests = [];
  final Map<String, Object? Function(http.Request)> routes = {};
  int statusFor401Once = 0;

  void on(String methodAndPath, Object? body) => routes[methodAndPath] = (_) => body;

  late final MockClient client = MockClient((req) async {
    requests.add(req);
    final key = '${req.method} ${req.url.path}';
    final handler = routes[key];
    if (handler == null) return http.Response('{"detail":"no route $key"}', 404);
    final out = handler(req);
    if (out is http.Response) return out;
    return http.Response(jsonEncode(out), 200, headers: {'content-type': 'application/json'});
  });

  http.Request last(String methodAndPath) =>
    requests.lastWhere((r) => '${r.method} ${r.url.path}' == methodAndPath);

  Map<String, Object?> lastBody(String methodAndPath) =>
    (jsonDecode(last(methodAndPath).body) as Map).cast<String, Object?>();

  /// Chat accounts double: never touches Zulip's real global store in Agora tests.
  final FakeChatSessions chat = FakeChatSessions();

  AgoraServices services({String token = 'dev:alice', TokenStore? store, PushService? push,
      TokenProvider? tokenProvider, SecureMessages? secure}) {
    final tokens = tokenProvider ?? DevTokenProvider(token);
    final keys = store ?? MemoryTokenStore();
    final api = JsonHttp(baseUrl: Uri.parse('http://api.test'), tokens: tokens, client: client);
    return AgoraServices(
      tokens: tokens,
      store: keys,
      push: push,
      chat: chat,
      // A phone where secure messages are not set up: the folder does not exist.
      secure: secure ?? SecureMessages(api, keys, folder: () async => Directory('${Directory.systemTemp.path}/agora-none')),
      agora: AgoraClient(api),
      mastodon: MastodonClient(JsonHttp(baseUrl: Uri.parse('http://social.test'), tokens: tokens, client: client)),
    );
  }
}

Map<String, Object?> statusJson(String id, {String content = '<p>Hello</p>',
    bool favourited = false, bool reblogged = false}) => {
  'id': id,
  'content': content,
  'created_at': '2026-12-05T10:00:00.000Z',
  'favourited': favourited,
  'reblogged': reblogged,
  'favourites_count': favourited ? 1 : 0,
  'reblogs_count': 0,
  'replies_count': 0,
  'visibility': 'public',
  'account': {'id': 'a1', 'username': 'bob', 'acct': 'bob', 'display_name': 'Bob'},
};

http.Response http401() => http.Response('{"detail":"unauthorized"}', 401);

/// Records chat sign-outs; [accounts] stands for the chat accounts stored on the phone.
class FakeChatSessions implements ChatSessions {
  int signOuts = 0;
  final Set<String> accounts = {};

  /// Whether the phone already holds the member's chat account (most tests: yes).
  bool connected = true;
  final List<ChatSession> added = [];

  @override
  Future<void> signOutAll() async {
    signOuts++;
    accounts.clear();
    connected = false;
  }

  @override
  Future<bool> hasAccount() async => connected;

  @override
  final ValueNotifier<int> lost = ValueNotifier(0);

  @override
  Future<void> add(ChatSession session) async {
    added.add(session);
    connected = true;
  }

  /// Conversations asked for: (id, topic, message id).
  final List<(String, String?, int?)> opened = [];

  @override
  Future<bool> openConversation(String conversationId, {String? topic, int? messageId}) async {
    opened.add((conversationId, topic, messageId));
    return true;
  }
}
