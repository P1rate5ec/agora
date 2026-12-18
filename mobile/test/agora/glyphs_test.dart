import 'dart:convert';
import 'dart:io';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/glyphs.dart';
import 'package:zulip/agora/widgets/agora_glyph.dart';

/// Kana and CJK ideographs: never used as icons or decoration (founder, 2026-12-18).
final _cjk = RegExp(r'[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]');

void main() {
  test('glyphs.dart matches infra/branding/glyphs.json (run infra/branding/scripts/gen-glyphs.mjs)', () {
    final src = jsonDecode(File('../infra/branding/glyphs.json').readAsStringSync()) as Map<String, dynamic>;
    final glyphs = (src['glyphs'] as Map<String, dynamic>).cast<String, Map<String, dynamic>>();
    check(agoraGlyphs.map((k, v) => MapEntry(k, v.en)))
      .deepEquals(glyphs.map((k, v) => MapEntry(k, v['en'] as String)));
    // Each entry names the Material icon given in the JSON (rounded + outlined).
    final dart = File('lib/agora/glyphs.dart').readAsStringSync();
    for (final MapEntry(:key, :value) in glyphs.entries) {
      final icon = value['icon'] as String;
      check(dart).contains("'$key': AgoraGlyphData(Icons.${icon}_rounded, Icons.${icon}_outlined,");
    }
    check(agoraRouteGlyphs).deepEquals(Map<String, String>.from(src['routes'] as Map));
    check(agoraGroupGlyphs).deepEquals(Map<String, String>.from(src['groups'] as Map));
    check(agoraStatusGlyphs).deepEquals(Map<String, String>.from(src['status'] as Map));
    check(agoraActionGlyphs).deepEquals(Map<String, String>.from(src['actions'] as Map));
  });

  test('one icon per meaning, all Material icons', () {
    final icons = agoraGlyphs.values.map((g) => g.icon.codePoint).toList();
    check(icons.toSet().length).equals(icons.length);
    for (final g in agoraGlyphs.values) {
      check(g.icon.fontFamily).equals('MaterialIcons');
      check(g.outlined.fontFamily).equals('MaterialIcons');
    }
  });

  test('no kanji or kana anywhere in the Agora screens (icons are Material icons)', () {
    final offenders = <String>[];
    for (final f in Directory('lib/agora').listSync(recursive: true).whereType<File>()) {
      if (!f.path.endsWith('.dart')) continue;
      final lines = f.readAsLinesSync();
      for (var i = 0; i < lines.length; i++) {
        if (_cjk.hasMatch(lines[i])) offenders.add('${f.path}:${i + 1}');
      }
    }
    check(offenders).isEmpty();
  });

  testWidgets('AgoraGlyph draws the Material icon in the icon colour, decorative by default', (tester) async {
    await tester.pumpWidget(const Directionality(textDirection: TextDirection.ltr,
      child: IconTheme(data: IconThemeData(color: Color(0xFF123456), size: 30),
        child: Center(child: AgoraGlyph('seek')))));
    final icon = tester.widget<Icon>(find.byType(Icon));
    check(icon.icon).equals(Icons.explore_rounded);
    check(tester.getSize(find.byType(AgoraGlyph))).equals(const Size(30, 30));
    final rendered = tester.widget<RichText>(find.descendant(
      of: find.byType(Icon), matching: find.byType(RichText)));
    check(rendered.text.style!.color).equals(const Color(0xFF123456));
    check(tester.getSemantics(find.byType(AgoraGlyph)).label).equals('');
  });

  testWidgets('AgoraGlyph outlined uses the outline form', (tester) async {
    await tester.pumpWidget(const Directionality(textDirection: TextDirection.ltr,
      child: Center(child: AgoraGlyph('bell', outlined: true))));
    check(tester.widget<Icon>(find.byType(Icon)).icon).equals(Icons.notifications_outlined);
  });

  testWidgets('AgoraGlyph with a label is announced by that label', (tester) async {
    await tester.pumpWidget(Directionality(textDirection: TextDirection.ltr,
      child: Center(child: AgoraGlyph.route('/settings', semanticLabel: 'Settings'))));
    check(tester.widget<Icon>(find.byType(Icon)).icon).equals(Icons.settings_rounded);
    expect(find.bySemanticsLabel('Settings'), findsOneWidget);
  });
}
