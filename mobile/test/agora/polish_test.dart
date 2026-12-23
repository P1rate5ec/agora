import 'dart:io';

import 'package:checks/checks.dart';
import 'package:flutter/rendering.dart' show RenderParagraph;
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/api/json_http.dart';
import 'package:zulip/agora/screens/settings.dart';
import 'package:zulip/agora/services.dart';
import 'package:zulip/agora/shell.dart';
import 'package:zulip/agora/theme.dart';
import 'package:zulip/agora/widgets/errors.dart';

import 'fake_http.dart';

/// The real app font, so text widths match a phone (tests otherwise draw every glyph as a square).
Future<void> loadAppFont() async {
  final loader = FontLoader(AgoraBrand.fontFamily);
  for (final w in ['Regular', 'Medium', 'Bold']) {
    final bytes = File('assets/JetBrains_Mono/JetBrainsMono-$w.ttf').readAsBytesSync();
    loader.addFont(Future.value(ByteData.sublistView(bytes)));
  }
  await loader.load();
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUpAll(loadAppFont);

  group('friendlyError', () {
    AgoraApiException api(int status, String message, [Json? detail]) =>
      AgoraApiException(status, message, detail);

    test('never shows routes, codes or exception names', () {
      for (final e in [
        api(403, 'finish the age check first (POST /v1/account/confirm-age)'),
        api(500, 'Internal Server Error'),
        api(404, 'no route GET /v1/x'),
        api(422, "[{'loc': ['body', 'x'], 'msg': 'field required'}]"),
        const SocketException('Connection refused'),
        http.ClientException('Failed host lookup'),
        StateError('Bad state'),
      ]) {
        final text = friendlyError(e);
        check(text).not((it) => it.contains('/v1'));
        check(text).not((it) => it.contains('Exception'));
        check(text).not((it) => it.contains('('));
        check(text).not((it) => it.contains('['));
      }
    });

    test('keeps sentences the server wrote for people', () {
      check(friendlyError(api(403, "We can't create an Agora account for you right now.")))
        .equals("We can't create an Agora account for you right now.");
      check(friendlyError(api(403, 'this feature is for members 18 or older')))
        .equals('This feature is for members 18 or older.');
      check(friendlyError(api(401, 'unauthorized')))
        .equals('Your session has ended. Sign in again to continue.');
      check(friendlyError(const SocketException('x')))
        .equals("Can't reach Agora. Check your connection and try again.");
      check(friendlyError(api(503, 'upstream down')))
        .equals('Agora had a problem on its side. Try again in a moment.');
    });
  });

  testWidgets('every tab label fits on one line on a 375pt-wide phone', (tester) async {
    tester.view.physicalSize = const Size(375, 812);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final fake = FakeBackend()
      ..on('GET /v1/feed/home', {'items': <Object>[], 'feed_linked': true})
      ..on('GET /v1/matching/collision', <String, Object?>{});
    await tester.pumpWidget(AgoraScope(services: fake.services(),
      child: MaterialApp(theme: AgoraBrand.theme(Brightness.dark),
        home: const AgoraShell(chats: Text('chats')))));
    await tester.pumpAndSettle();
    final bar = find.byType(NavigationBar);
    for (final label in ['Home', 'Discover', 'Questions', 'Chats', 'Alerts', 'Profile']) {
      final text = find.descendant(of: bar, matching: find.text(label));
      expect(text, findsOneWidget);
      final para = tester.renderObject<RenderParagraph>(
        find.descendant(of: text, matching: find.byType(RichText)));
      // One line: the paragraph is no taller than one line of the 11pt label style.
      check(para.size.height).isLessOrEqual(11 * 1.2 + 0.5);
      check(para.didExceedMaxLines).isFalse();
    }
  });

  testWidgets('Export my data asks first and never writes to the clipboard', (tester) async {
    String? clipboard;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') clipboard = (call.arguments as Map)['text'] as String?;
      return null;
    });
    final fake = FakeBackend()..on('POST /v1/account/export', {'account': <String, Object?>{}});
    await tester.pumpWidget(AgoraScope(services: fake.services(),
      child: const MaterialApp(home: SettingsScreen())));
    await tester.scrollUntilVisible(find.byKey(const Key('export-data')), 100);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('export-data')));
    await tester.pumpAndSettle();
    expect(find.text('Export your data?'), findsOneWidget);
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    check(fake.requests).isEmpty();
    check(clipboard).isNull();
    expect(find.textContaining('clipboard'), findsNothing);
  });
}
