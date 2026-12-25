import 'dart:async';

import 'package:checks/checks.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/push/push.dart';
import 'package:zulip/agora/services.dart';
import 'package:zulip/agora/shell.dart';
import 'package:zulip/notifications/open.dart';
import 'package:zulip/notifications/receive.dart';

import 'fake_http.dart';

class FakePushSource extends PushTokenSource {
  FakePushSource({this.tokenValue = 'apns-1', this.initial});

  String? tokenValue;
  PushTap? initial;
  final refreshes = StreamController<String>.broadcast();
  final tapEvents = StreamController<PushTap>.broadcast();

  @override
  String get platform => 'ios';

  @override
  Future<String?> token() async => tokenValue;

  @override
  Stream<String> get tokenRefresh => refreshes.stream;

  @override
  Stream<PushTap> get taps => tapEvents.stream;

  @override
  Future<PushTap?> initialTap() async => initial;
}

/// Answers [token] once [later] completes (the first question, at the start), then with [answer].
class SlowPushSource extends FakePushSource {
  final later = Completer<String?>(), answer = Completer<String?>();
  bool _asked = false;

  @override
  Future<String?> token() {
    if (_asked) return answer.future;
    _asked = true;
    return later.future;
  }
}

void main() {
  test('kind to tab mapping', () {
    check(tabForNotificationKind('chat.message')).equals(AgoraTab.chats);
    check(tabForNotificationKind('feed.favourite')).equals(AgoraTab.home);
    check(tabForNotificationKind('request_received')).equals(AgoraTab.discover);
    check(tabForNotificationKind('interview.rate_due')).equals(AgoraTab.discover);
    check(tabForNotificationKind('group_invite')).equals(AgoraTab.notifications);
    check(tabForNotificationKind(null)).equals(AgoraTab.notifications);
    check(PushTap.fromData({'kind': 'chat.message', 'item_id': 'n1'}).itemId).equals('n1');
  });

  test('registers the token, re-registers on refresh, unregisters on stop', () async {
    final fake = FakeBackend()
      ..on('POST /v1/notifications/devices', {'ok': true})
      ..on('DELETE /v1/notifications/devices', {'ok': true});
    final src = FakePushSource();
    final push = PushService(agora: fake.services().agora, source: src, appVersion: '1.0');
    await push.start();
    check(fake.lastBody('POST /v1/notifications/devices'))
      .deepEquals({'platform': 'ios', 'token': 'apns-1', 'app_version': '1.0'});
    src.refreshes.add('apns-2');
    await Future<void>.delayed(Duration.zero);
    check(fake.lastBody('POST /v1/notifications/devices')['token']).equals('apns-2');
    await push.stop();
    check(fake.last('DELETE /v1/notifications/devices').url.queryParameters['token']).equals('apns-2');
  });

  test('a start still waiting for its token when the member signs out registers nothing', () async {
    final fake = FakeBackend()..on('DELETE /v1/notifications/devices', {'ok': true});
    final src = SlowPushSource();
    final push = PushService(agora: fake.services().agora, source: src);
    final started = push.start();
    await Future<void>.delayed(Duration.zero);
    src.answer.complete(null);
    await push.stop();
    src.later.complete('apns-late');
    await started;
    check(fake.requests.where((r) => r.method == 'POST')).isEmpty();
  });

  test('on iPhone a tapped Agora push reaches the shell, before and after it listens', () async {
    debugDefaultTargetPlatformOverride = TargetPlatform.iOS;
    addTearDown(() => debugDefaultTargetPlatformOverride = null);
    addTearDown(() => NotificationOpenService.agoraTap.value = null);
    final source = FirebasePushTokenSource();
    NotificationOpenService.agoraTap.value = {'kind': 'question.answer', 'item_id': 'n1', 'aps': <String, Object?>{}};
    check((await source.initialTap())!.itemId).equals('n1');
    check(await source.initialTap()).isNull();
    final got = <String?>[];
    final sub = source.taps.listen((t) => got.add(t.itemId));
    addTearDown(sub.cancel);
    await Future<void>.delayed(Duration.zero);
    NotificationOpenService.agoraTap.value = {'kind': 'chat.message', 'item_id': 'n2'};
    await Future<void>.delayed(Duration.zero);
    check(got).deepEquals(['n2']);
    check(NotificationOpenService.agoraTap.value).isNull();
  });

  test('on iPhone the refreshed token is the one Apple gave, from the notification service', () async {
    debugDefaultTargetPlatformOverride = TargetPlatform.iOS;
    addTearDown(() => debugDefaultTargetPlatformOverride = null);
    addTearDown(() => NotificationService.instance.token.value = null);
    final got = <String>[];
    final sub = FirebasePushTokenSource().tokenRefresh.listen(got.add);
    addTearDown(sub.cancel);
    await Future<void>.delayed(Duration.zero);
    NotificationService.instance.token.value = 'apns-9';
    await Future<void>.delayed(Duration.zero);
    check(got).deepEquals(['apns-9']);
  });

  test('no token: nothing registered, no crash', () async {
    final fake = FakeBackend();
    final push = PushService(agora: fake.services().agora, source: FakePushSource(tokenValue: null));
    await push.start();
    check(fake.requests).isEmpty();
  });

  testWidgets('a tapped push switches the shell tab', (tester) async {
    final fake = FakeBackend()
      ..on('GET /v1/feed/home', {'items': <Object>[], 'feed_linked': true})
      ..on('GET /v1/notifications', {'items': <Object>[], 'unread_count': 0})
      ..on('GET /api/v1/notifications', <Object>[]);
    final s = fake.services();
    final src = FakePushSource(tokenValue: null);
    final services = AgoraServices(agora: s.agora, mastodon: s.mastodon, tokens: s.tokens,
      push: PushService(agora: s.agora, source: src));
    await tester.pumpWidget(AgoraScope(services: services,
      child: const MaterialApp(home: AgoraShell(chats: Text('chats-placeholder')))));
    await tester.pumpAndSettle();
    await services.push.start();
    src.tapEvents.add(const PushTap(kind: 'chat.message'));
    await tester.pumpAndSettle();
    final bar = tester.widget<NavigationBar>(find.byType(NavigationBar));
    check(bar.selectedIndex).equals(AgoraTab.chats.index);
    services.push.openTab(AgoraTab.profile);
    await tester.pump();
    check(tester.widget<NavigationBar>(find.byType(NavigationBar)).selectedIndex)
      .equals(AgoraTab.profile.index);
  });
}
