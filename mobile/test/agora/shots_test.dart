/// Pictures of the screens, to look at: `AGORA_SHOTS=<folder> flutter test test/agora/shots_test.dart`.
/// Skipped without that folder. `AGORA_SHOTS_ONLY` keeps the names that contain it (`|` between several);
/// `AGORA_SHOTS_LOOKS` picks from [_looks]. Real fonts and pixels, but no phone: status bar and keyboard are not there.
library;

import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/services.dart';
import 'package:zulip/agora/theme.dart';

import 'every_screen.dart';
import 'everything.dart';
import 'screen_helpers.dart';

/// Name -> size in points, safe areas, brightness, text scale.
const _looks = <String, (Size, EdgeInsets, Brightness, double)>{
  'se-dark': (Size(375, 667), EdgeInsets.only(top: 20), Brightness.dark, 1),
  'max-light': (Size(440, 956), EdgeInsets.only(top: 62, bottom: 34), Brightness.light, 1),
  'max-dark': (Size(440, 956), EdgeInsets.only(top: 62, bottom: 34), Brightness.dark, 1),
  'se-large': (Size(375, 667), EdgeInsets.only(top: 20), Brightness.dark, 2),
};

Future<void> _fonts() async {
  Future<void> load(String family, List<String> files) async {
    final loader = FontLoader(family);
    for (final f in files) {
      loader.addFont(Future.value(ByteData.sublistView(File(f).readAsBytesSync())));
    }
    await loader.load();
  }
  final sdk = File(Platform.resolvedExecutable).parent.path.split('/bin/cache/').first;
  await load('JetBrains Mono', [for (final w in ['Regular', 'Medium', 'Bold', 'ExtraBold', 'Italic'])
    'assets/JetBrains_Mono/JetBrainsMono-$w.ttf']);
  await load('MaterialIcons', ['$sdk/bin/cache/artifacts/material_fonts/MaterialIcons-Regular.otf']);
}

void main() {
  final out = Platform.environment['AGORA_SHOTS'];
  final only = (Platform.environment['AGORA_SHOTS_ONLY'] ?? '').split('|');
  final looks = (Platform.environment['AGORA_SHOTS_LOOKS'] ?? 'se-dark,max-light').split(',');
  if (out == null) {
    test('pictures of the screens', () {}, skip: 'set AGORA_SHOTS to a folder');
    return;
  }
  setUpAll(_fonts);
  Directory(out).createSync(recursive: true);

  for (final look in looks) {
    final (size, padding, brightness, scale) = _looks[look]!;
    for (final MapEntry(key: name, value: build) in everyScreen.entries) {
      if (!only.any(name.contains)) continue;
      testWidgets('$look: $name', (tester) async {
        debugDisableShadows = false;
        const dpr = 2.0;
        tester.view
          ..physicalSize = size * dpr
          ..devicePixelRatio = dpr
          ..padding = FakeViewPadding(top: padding.top * dpr, bottom: padding.bottom * dpr)
          ..viewPadding = FakeViewPadding(top: padding.top * dpr, bottom: padding.bottom * dpr);
        addTearDown(tester.view.reset);
        final s = everything().services(tokenProvider: BrowserTokens());
        await s.launchFeatures.refresh();
        final key = GlobalKey();
        await tester.pumpWidget(RepaintBoundary(key: key, child: AgoraScope(services: s, child: MaterialApp(
          debugShowCheckedModeBanner: false, theme: AgoraBrand.theme(brightness), home: build(),
          builder: (context, w) => MediaQuery(data: MediaQuery.of(context).copyWith(
            textScaler: TextScaler.linear(scale)), child: w!)))));
        await tester.pumpAndSettle();
        await tester.runAsync(() async {
          final boundary = key.currentContext!.findRenderObject()! as RenderRepaintBoundary;
          final image = await boundary.toImage(pixelRatio: 1);
          final png = await image.toByteData(format: ui.ImageByteFormat.png);
          File('$out/${look}__${name.replaceAll(RegExp('[^A-Za-z0-9]+'), '-')}.png')
            .writeAsBytesSync(png!.buffer.asUint8List());
        });
        debugDisableShadows = true;
      });
    }
  }
}
