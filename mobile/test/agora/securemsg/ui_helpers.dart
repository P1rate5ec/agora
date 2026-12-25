/// The secure-messages screens on fake phones that share one fake server. The encryption is real and partly runs
/// outside the test's clock, so these tests wait for what should appear ([until]) instead of settling once.
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/auth/device_wipe.dart' show deviceOwnerKey;
import 'package:zulip/agora/auth/token_provider.dart';
import 'package:zulip/agora/securemsg/client.dart';
import 'package:zulip/agora/securemsg/ui/home.dart';
import 'package:zulip/agora/services.dart';
import 'package:zulip/agora/theme.dart';

import '../fake_http.dart';
import '../screen_helpers.dart' show BrowserTokens;
import 'fake_server.dart';

class SecureWorld {
  SecureWorld(this.tester) {
    addTearDown(() {
      for (final p in phones) {
        p.throwAway();
      }
    });
  }

  final WidgetTester tester;
  final server = FakeSecureServer();
  final backend = FakeBackend()..on('GET /v1/features', {'modules': {'securemsg': 'labs'}})
    ..on('POST /v1/avatars/batch', {'items': <String, Object?>{}});
  final phones = <FakePhone>[];
  final tokens = BrowserTokens();

  FakePhone phone(String user) {
    final p = FakePhone(server, user);
    phones.add(p);
    return p;
  }

  /// Real work outside the widgets: another person's phone.
  Future<T> real<T>(Future<T> Function() f) async => (await tester.runAsync(f)) as T;
  Future<SecureDevice> member(String user, [String name = 'Phone']) => real(() => phone(user).setUp(name));

  Future<AgoraServices> services(FakePhone p, {TokenProvider? as}) async {
    await p.keys.write(deviceOwnerKey, p.user);
    final s = backend.services(tokenProvider: as ?? tokens, store: p.keys, secure: p.session);
    await s.launchFeatures.refresh();
    return s;
  }

  /// Secure messages on [p]'s screen: 360 x 740 unless [size] says otherwise.
  Future<AgoraServices> open(FakePhone p, {Widget? child, double textScale = 1, Brightness brightness = Brightness.dark,
      Size size = const Size(360, 740)}) async {
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    // Screens stop their timers when they go; the archive closes with the last one.
    addTearDown(() => tester.pumpWidget(const SizedBox()));
    final s = await services(p);
    await tester.pumpWidget(AgoraScope(services: s, child: MaterialApp(key: UniqueKey(), debugShowCheckedModeBanner: false,
      theme: AgoraBrand.theme(brightness), home: child ?? const SecureMessagesScreen(), builder: (context, w) => MediaQuery(
        data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(textScale)), child: w!))));
    return s;
  }

  /// Lets everything run until [done], at most about [seconds].
  Future<void> wait(bool Function() done, {int seconds = 60, String what = 'it'}) async {
    final watch = Stopwatch()..start();
    while (!done()) {
      if (watch.elapsed.inSeconds > seconds) {
        fail('$what never came. On the screen: ${[for (final t in tester.widgetList<Text>(find.byType(Text))) t.data ?? t.textSpan?.toPlainText()]}');
      }
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 5)));
      await tester.pump(const Duration(milliseconds: 100));
    }
    await tester.pump(const Duration(milliseconds: 400)); // a page on its way in
    await tester.pump(const Duration(milliseconds: 400));
  }
  Future<void> until(Finder f, {int seconds = 60}) => wait(() => f.evaluate().isNotEmpty, seconds: seconds, what: '$f');
  Future<void> gone(Finder f) => wait(() => f.evaluate().isEmpty, what: 'the end of $f');

  Future<void> tap(Finder f) async {
    await until(f);
    await tester.ensureVisible(f.first);
    await tester.pump(const Duration(milliseconds: 300));
    await tester.tap(f.first);
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pump(const Duration(milliseconds: 400));
  }
  Future<void> type(Finder f, String text) async {
    await until(f);
    await tester.ensureVisible(f);
    await tester.enterText(f, text);
    await tester.pump(const Duration(milliseconds: 100));
  }
  Future<void> back() async {
    await tester.pageBack();
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pump(const Duration(milliseconds: 400));
  }

  /// Agora's app goes behind another one, or comes back.
  Future<void> lifecycle(AppLifecycleState state) async {
    tester.binding.handleAppLifecycleStateChanged(state);
    await tester.pump();
  }
}

Finder k(String key) => find.byKey(Key(key));
Finder says(String text) => find.textContaining(text, findRichText: true);
