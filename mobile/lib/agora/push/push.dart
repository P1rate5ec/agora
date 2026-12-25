import 'dart:async';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/foundation.dart';

import '../../notifications/open.dart';
import '../../notifications/receive.dart';
import '../api/agora_client.dart';

/// Tabs of the Agora shell, in bottom-bar order.
enum AgoraTab { home, discover, questions, chats, notifications, profile }

/// Which tab a tapped push opens. `kind` is the relay's `kind` field
/// (notifications module: `chat.message`, `feed.<type>`, `requests.*`, ...).
AgoraTab tabForNotificationKind(String? kind) {
  final k = kind ?? '';
  if (k.startsWith('chat') || k.startsWith('zulip')) return AgoraTab.chats;
  if (k.startsWith('feed')) return AgoraTab.home;
  if (k.startsWith('questions.')) return AgoraTab.questions;
  if (k.startsWith('request') || k.startsWith('match') || k.startsWith('interview')) {
    return AgoraTab.discover;
  }
  return AgoraTab.notifications;
}

/// A tapped Agora push, as delivered by our relay
/// (`services/agora/modules/notifications`: title + `kind` + `item_id`).
class PushTap {
  const PushTap({this.kind, this.itemId, this.explicitTab, this.conversationId, this.topic, this.messageId});

  factory PushTap.fromData(Map<String, Object?> data) =>
    PushTap(kind: data['kind'] as String?, itemId: data['item_id'] as String?);

  final String? kind;
  final String? itemId;
  /// Set for in-app navigation; pushes derive the tab from [kind].
  final AgoraTab? explicitTab;

  /// The chat to open once the Chats tab shows (in-app navigation; a push carries only [itemId]).
  final String? conversationId;
  final String? topic;
  final int? messageId;

  AgoraTab get tab => explicitTab ?? tabForNotificationKind(kind);
}

/// Platform push token + tap events. Real one: [FirebasePushTokenSource].
abstract class PushTokenSource {
  /// `ios` or `android` (matches `DeviceIn.platform`).
  String get platform;

  /// APNs device token on iOS (our relay talks to APNs directly),
  /// FCM registration token on Android. Null if unavailable.
  Future<String?> token();

  Stream<String> get tokenRefresh => const Stream.empty();

  /// Taps on notifications while the app was running or in background.
  Stream<PushTap> get taps => const Stream.empty();

  /// The tap that launched the app, if any.
  Future<PushTap?> initialTap() async => null;

  /// Sign-out: drop this device's push token so the next member gets a fresh one and
  /// nothing sent to the old token (or a server row we failed to delete) reaches the phone.
  Future<void> deleteToken() async {}
}

/// Used in tests and when Firebase is not configured.
class NoPushTokenSource extends PushTokenSource {
  @override
  String get platform => 'android';

  @override
  Future<String?> token() async => null;
}

/// firebase_messaging. Relies on Zulip's `NotificationService.start()`
/// (inside `ZulipApp`) having called `Firebase.initializeApp`, which it only
/// does when the build has Agora's Firebase options (`lib/firebase_options.dart`);
/// otherwise [token] fails and returns null, and the app runs without push.
/// Never run on a device (2026-12-05).
class FirebasePushTokenSource extends PushTokenSource {
  FirebaseMessaging get _fm => FirebaseMessaging.instance;

  static bool get _ios => defaultTargetPlatform == TargetPlatform.iOS;

  /// Firebase is started beside the app, not before it: wait for it instead of taking "not yet" for "no push".
  Future<void> _ready() async {
    for (var i = 0; i < 40 && Firebase.apps.isEmpty; i++) {
      await Future<void>.delayed(const Duration(milliseconds: 250));
    }
  }

  @override
  String get platform => _ios ? 'ios' : 'android';

  @override
  Future<String?> token() async {
    try {
      await _ready();
      if (!_ios) return await _fm.getToken();
      // Apple hands its token over a moment after the start.
      for (var i = 0; i < 5; i++) {
        if (await _fm.getAPNSToken() case final String t) return t;
        await Future<void>.delayed(const Duration(seconds: 2));
      }
      return null;
    } on Object catch (e) {
      debugPrint('Agora push: no token ($e)');
      return null;
    }
  }

  /// The chat side's own copy of the token (`NotificationService`): Apple's on iOS, Google's on Android, set once the
  /// member allowed notifications and again whenever it changes. Never `onTokenRefresh` here: on iOS that is Google's
  /// token, which our server would hand to Apple in vain.
  @override
  Stream<String> get tokenRefresh => _changes(NotificationService.instance.token);

  @override
  Future<void> deleteToken() async {
    try {
      await _fm.deleteToken();
    } on Object catch (e) {
      debugPrint('Agora push: could not delete token ($e)');
    }
  }

  @override
  Stream<PushTap> get taps => _ios
    ? _changes(NotificationOpenService.agoraTap).map((data) {
        NotificationOpenService.agoraTap.value = null;
        return PushTap.fromData(data);
      })
    : FirebaseMessaging.onMessageOpenedApp
        .where((m) => m.data.containsKey('kind'))
        .map((m) => PushTap.fromData(m.data.cast<String, Object?>()));

  @override
  Future<PushTap?> initialTap() async {
    if (_ios) {
      final data = NotificationOpenService.agoraTap.value;
      NotificationOpenService.agoraTap.value = null;
      return data == null ? null : PushTap.fromData(data);
    }
    try {
      await _ready();
      final m = await _fm.getInitialMessage();
      if (m == null || !m.data.containsKey('kind')) return null;
      return PushTap.fromData(m.data.cast<String, Object?>());
    } on Object {
      return null;
    }
  }
}

/// The values [source] takes from now on, without the empty ones.
Stream<T> _changes<T extends Object>(ValueListenable<T?> source) {
  late final StreamController<T> out;
  void tell() {
    if (source.value case final T v) out.add(v);
  }
  out = StreamController<T>(onListen: () => source.addListener(tell), onCancel: () => source.removeListener(tell));
  return out.stream;
}

/// Registers this device with `POST /v1/notifications/devices` after sign-in,
/// re-registers on token refresh, unregisters (`DELETE /devices?token=`) on
/// sign-out, and turns taps into tab requests for the shell.
class PushService {
  PushService({required this.agora, required this.source, this.appVersion = ''});

  final AgoraClient agora;
  final PushTokenSource source;
  final String appVersion;

  /// The shell listens and switches tab.
  final ValueNotifier<PushTap?> lastTap = ValueNotifier(null);

  String? registeredToken;
  StreamSubscription<String>? _refreshSub;
  StreamSubscription<PushTap>? _tapSub;

  /// Which sign-in this is: a start still waiting for its token after the member left must not register it.
  int _run = 0;

  Future<void> start() async {
    final run = _run;
    _tapSub ??= source.taps.listen((t) => lastTap.value = t);
    final initial = await source.initialTap();
    if (run != _run) return;
    if (initial != null) lastTap.value = initial;
    _refreshSub ??= source.tokenRefresh.listen(_register);
    final t = await source.token();
    if (t != null && run == _run) await _register(t);
  }

  Future<void> _register(String token) async {
    if (token == registeredToken) return;
    try {
      await agora.registerDevice(platform: source.platform, token: token, appVersion: appVersion);
      registeredToken = token;
    } on Object catch (e) {
      debugPrint('Agora push: device registration failed ($e)');
    }
  }

  /// In-app navigation to a tab (e.g. "Open chat" after accepting a request).
  void openTab(AgoraTab tab) => lastTap.value = PushTap(kind: 'app.open', explicitTab: tab);

  /// Opens one chat in the Chats tab; just the tab when [conversationId] is null (the chat is not open yet).
  void openChat(String? conversationId, {String? topic, int? messageId}) => lastTap.value = PushTap(
    kind: 'app.open', explicitTab: AgoraTab.chats, conversationId: conversationId, topic: topic,
    messageId: messageId);

  /// Call before signing out (needs the still-valid access token). Unregisters this
  /// device from the server (the token registered this session, else the current
  /// platform token, so a registration from an earlier app run is removed too), then
  /// deletes the platform token and forgets any pending tap.
  Future<void> stop() async {
    _run++;
    await _refreshSub?.cancel();
    await _tapSub?.cancel();
    _refreshSub = null;
    _tapSub = null;
    String? t = registeredToken;
    try {
      t ??= await source.token();
    } on Object {
      t = null;
    }
    if (t != null) {
      try {
        await agora.unregisterDevice(t);
      } on Object catch (e) {
        debugPrint('Agora push: unregister failed ($e)');
      }
    }
    registeredToken = null;
    await source.deleteToken();
    lastTap.value = null;
  }

}
