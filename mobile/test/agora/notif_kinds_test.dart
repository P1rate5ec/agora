import 'dart:convert';
import 'dart:io';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:zulip/agora/api/agora_models.dart';
import 'package:zulip/agora/features/launch_features.dart';
import 'package:zulip/agora/glyphs.dart';
import 'package:zulip/agora/links.dart';
import 'package:zulip/agora/notif_kinds.g.dart';
import 'package:zulip/agora/notif_words.dart';

import 'fake_http.dart';

Map<String, dynamic> _json(String path) => jsonDecode(File('../services/agora/$path').readAsStringSync()) as Map<String, dynamic>;

/// The phone and the server agree on every kind of notification and every switched-off feature.
void main() {
  final modules = _json('modules/notifications/data/kinds.json')['modules'] as Map<String, dynamic>;
  final kinds = {for (final m in modules.values) ...((m as Map)['kinds'] as Map? ?? const {}).keys.cast<String>()};

  test('every kind the server sends has a row, an icon and a name; none shows its raw kind', () {
    check(kinds.length).isGreaterThan(100);
    for (final kind in kinds) {
      final row = notifRow(kind);
      check(because: kind, row).isNotNull();
      check(because: kind, agoraGlyphs).containsKey(row!.icon);
      check(because: kind, notifCategoryWords).containsKey(row.category);
      check(because: kind, notifTitle(kind)).not((t) => t.contains(RegExp('[._]')));
    }
    check(notifTitle('newthing.happened')).equals('Something new on Agora');
    check(notifGlyph('newthing.happened', 'agora')).equals('bell');
  });

  test('every switch has a name', () {
    final toggles = {for (final r in [...notifPrefixes.values, ...notifKinds.values]) ?r.toggle};
    check(toggles.difference(notifSwitchWords.keys.toSet())).isEmpty();
  });

  test('every kind opens something when the server names its page', () {
    final nowhere = [for (final k in kinds) if (linkFor(AgoraNotification(id: 'n', kind: k,
      data: const {'link': '/somewhere'})) == null) k];
    check(nowhere).isEmpty();
  });

  test('settings list only features that are on, and staff switches only for staff', () async {
    final fake = FakeBackend()..on('GET /v1/features', {'modules': {'requests': 'core', 'vault': 'labs'}, 'staff': false});
    final on = fake.services().launchFeatures;
    await on.refresh();
    final shown = notifSwitches(on);
    final all = {for (final s in shown.values) ...s};
    check(all).contains('vault');
    check(all).contains('connect_request');
    check(all).not((s) => s.contains('escrow'));
    check(shown).not((s) => s.containsKey('staff'));
    fake.on('GET /v1/features', {'modules': {'staffaudit': 'core'}, 'staff': true});
    await on.refresh();
    check(notifSwitches(on)).containsKey('staff');
  });

  test('every switched-off feature is one the phone knows to hide', () {
    final manifest = _json('release_manifest.json')['modules'] as Map<String, dynamic>;
    final off = {for (final MapEntry(:key, :value) in manifest.entries) if ((value as Map)['channel'] != 'core') key};
    check(off).isNotEmpty();
    check(off.difference({...Feature.tools, Feature.bots})).isEmpty();
    check(off.intersection(coreFeatures)).isEmpty();
  });
}
