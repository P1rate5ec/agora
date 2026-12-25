import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/api/json_http.dart' show obj;
import 'package:zulip/agora/features/vault_screen.dart';
import 'package:zulip/agora/vault/screens/content_view.dart';
import 'package:zulip/agora/vault/screens/entries.dart';
import 'package:zulip/agora/vault/screens/entry.dart';
import 'package:zulip/agora/vault/screens/helping_others.dart';
import 'package:zulip/agora/vault/screens/key.dart';
import 'package:zulip/agora/vault/screens/new_entry.dart';
import 'package:zulip/agora/vault/screens/proof.dart';
import 'package:zulip/agora/vault/screens/recovery.dart';
import 'package:zulip/agora/vault/screens/recovery_key.dart';
import 'package:zulip/agora/vault/screens/recovery_request.dart';
import 'package:zulip/agora/vault/screens/share.dart';
import 'package:zulip/agora/vault/screens/shared_with_me.dart';
import 'package:zulip/agora/vault/screens/trusted_contacts.dart';
import 'package:zulip/agora/vault/vault_api.dart';
import 'package:zulip/agora/vault/vault_content.dart';
import 'package:zulip/agora/vault/vault_crypto.dart';

import 'vault_fake.dart';

/// Everything a screen may need, with something on every one of them.
class _World {
  final VaultServer v = VaultServer();
  late final VaultIdentity me, other;
  late final VaultRow row;
  late final OpenedContent content;

  Future<void> build() async {
    other = await VaultIdentity.fromSeed(List.filled(32, 7));
    await v.withKey(3);
    final before = await v.keys.local();
    await v.addEntry(before!, 'locked', title: 'Older');
    me = await v.withKey(1);
    final key = await v.addEntry(me, 'Try graphene ink on the flexible sensor. ' * 6, title: 'Printed sensors, plan B');
    await v.addEntry(me, '', bytes: List.filled(5000, 1),
      file: const VaultFileInfo(name: 'calibration run 7, sensor 12.xlsx', type: 'application/x-excel', size: 5000));
    row = (await readRows([VaultEntry.fromJson(v.entries[1])], me)).single;
    content = await openContent(VaultEntry.fromJson(v.entries[1]), key);
    v.entries[1]['active_shares'] = 2;
    await v.addShared(me, 'x');
    v.contactKey('u2', other, recent: true, verified: '0' * 64);
    v.contactKey('u3', other);
    v.shares['v2'] = [for (final (i, s) in ['active', 'expired', 'revoked', 'unavailable'].indexed) {'id': 's$i',
      'recipient_id': 'u2', 'recipient_name': i == 3 ? null : 'Bob Reyes', 'expires_at': later, 'state': s, 'views': i,
      'revoked_at': s == 'revoked' ? when : null, 'watermark_id': 'wm_1234abcd', 'recipient_key_changed': true}];
    v.history = [{'fingerprint': 'ab' * 32, 'created_at': when, 'retired_at': when},
      {'fingerprint': 'cd' * 32, 'created_at': when, 'retired_at': null}];
    v.backup = {'ciphertext': 'x', 'nonce': 'x', 'key_check': 'x', 'updated_at': when};
    v.contacts = {'threshold': 2, 'matches_backup': true, 'contacts': [
      for (final (i, n) in VaultServer.names.entries.indexed) {'contact_id': n.key, 'display_name': n.value, 'can_help': i > 0}]};
    await v.askMe(me, other);
  }

  late final Map<String, Widget Function()> screens = {
    'vault': () => const VaultScreen(),
    'shared with me': () => const VaultScreen(initialTab: VaultScreen.sharedTab),
    'new entry': () => NewVaultEntryScreen(identity: me),
    'entry': () => VaultEntryScreen(row: row),
    'history': () => const EntryHistoryScreen(entryId: 'v2'),
    'proof': () => EntryProofScreen(row: row),
    'check a proof': () => const ProofCheckScreen(),
    'share': () => ShareEntryScreen(row: row),
    'shared content': () => SharedContentScreen(share: VaultShare.fromJson(obj(v.sharedWithMe.single)), content: content,
      mark: const VaultMark(name: 'Ada Byron', watermarkId: 'wm_0000feedbeef')),
    'key': () => VaultKeyScreen(keys: v.keys),
    'save key file': () => SaveKeyFileScreen(identity: me),
    'open key file': () => const OpenKeyFileScreen(title: 'Restore your vault key', action: 'Use this key', help: 'Choose the file.'),
    'recovery': () => VaultRecoveryScreen(keys: v.keys),
    'recovery key': () => RecoveryKeyScreen(keys: v.keys, replaces: StoredBackup.fromJson(obj(v.backup))),
    'restore': () => RestoreWithKeyScreen(keys: v.keys),
    'ask contacts': () => RecoveryRequestScreen(keys: v.keys),
    'trusted contacts': () => TrustedContactsScreen(keys: v.keys, backup: StoredBackup.fromJson(obj(v.backup))),
    'approve': () => ApproveRecoveryScreen(keys: v.keys, request: IncomingRequest.fromJson(obj(v.incoming.single))),
  };

  /// Taps that bring out the fuller state of a screen.
  static final Map<String, Future<void> Function(WidgetTester)> open = {
    'share': (t) async {
      await tap(t, find.byKey(const Key('share-with')));
      await tap(t, find.text('Bob Reyes').last);
    },
    'recovery key': (t) => tap(t, find.text('Make my recovery key')),
    'approve': (t) => tap(t, find.byType(CheckboxListTile)),
    'trusted contacts': (t) async {
      for (final n in VaultServer.names.values) {
        await tap(t, find.text(n));
      }
    },
  };
}

const _names = ['vault', 'shared with me', 'new entry', 'entry', 'history', 'proof', 'check a proof', 'share', 'shared content',
  'key', 'save key file', 'open key file', 'recovery', 'recovery key', 'restore', 'ask contacts', 'trusted contacts', 'approve'];

/// VAULT_SHOTS=folder also saves a picture of each screen, to look at.
final _shots = Platform.environment['VAULT_SHOTS'];

Future<void> _picture(WidgetTester tester, String name) async {
  if (_shots == null) return;
  final view = tester.renderObject<RenderRepaintBoundary>(find.byType(RepaintBoundary).first);
  await tester.runAsync(() async {
    final image = await view.toImage(pixelRatio: 1.5);
    final png = await image.toByteData(format: ui.ImageByteFormat.png);
    File('$_shots/${name.replaceAll(' ', '-')}.png').writeAsBytesSync(png!.buffer.asUint8List());
  });
}

void main() {
  setUpAll(() async {
    if (_shots == null) return;
    for (final (family, path) in const [('JetBrains Mono', 'assets/JetBrains_Mono'), ('MaterialIcons', '')]) {
      final files = path.isEmpty
        ? [File('/home/user/flutter/bin/cache/artifacts/material_fonts/MaterialIcons-Regular.otf')]
        : [for (final f in Directory(path).existsSync() ? Directory(path).listSync() : const <FileSystemEntity>[])
            if (f is File && f.path.endsWith('.ttf')) f];
      final loader = FontLoader(family);
      for (final f in files) {
        loader.addFont(f.readAsBytes().then((b) => ByteData.sublistView(b)));
      }
      await loader.load();
    }
  });

  for (final name in _names) {
    for (final b in Brightness.values) {
      testWidgets('${b.name}: $name', (tester) async {
        final semantics = tester.ensureSemantics();
        final w = _World();
        await tester.runAsync(w.build);
        await show(tester, w.v, w.screens[name]!(), brightness: b);
        await _World.open[name]?.call(tester);
        expect(find.text('Try again'), findsNothing);
        await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
        await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
        // Measured with the test font's solid boxes; real letters are too thin at this scale to measure.
        if (_shots == null) await expectLater(tester, meetsGuideline(textContrastGuideline));
        await _picture(tester, '$name-${b.name}');
        semantics.dispose();
      });
    }

    // Overflow fails the test by itself.
    testWidgets('twice the text size: $name', (tester) async {
      final w = _World();
      await tester.runAsync(w.build);
      await show(tester, w.v, w.screens[name]!(), textScale: 2);
      await _World.open[name]?.call(tester);
    });
  }

  testWidgets('no wrong promises or codes on any screen', (tester) async {
    final w = _World();
    await tester.runAsync(w.build);
    expect(w.screens.keys, unorderedEquals(_names));
    for (final MapEntry(key: name, value: build) in w.screens.entries) {
      await show(tester, w.v, KeyedSubtree(key: ValueKey(name), child: build()));
      final words = [for (final t in tester.widgetList<Text>(find.byType(Text))) t.data ?? ''].join('\n');
      expect(words.toLowerCase(), isNot(contains('end-to-end')), reason: name);
      expect(words, isNot(matches(RegExp(r'hmac|sha256|local_chain|wm_|\bu[1-4]\b|\bv[12]\b|[\u3400-\u9fff]|\bnull\b|\{'))), reason: name);
    }
  });

  testWidgets('errors say what to do, and trying again works', (tester) async {
    final v = VaultServer();
    await tester.runAsync(() => v.withKey(1));
    final list = v.fake.routes['GET /v1/vault/entries']!;
    v.fake.routes['GET /v1/vault/entries'] = (_) => answer(503, {'detail': 'x'});
    await show(tester, v, const VaultScreen());
    expect(find.textContaining('Agora had a problem on its side'), findsOneWidget);
    v.fake.routes['GET /v1/vault/entries'] = list;
    await tap(tester, find.text('Try again'));
    expect(find.textContaining('No entries yet'), findsOneWidget);
  });

  testWidgets('switched off for this member: says so and asks the server nothing', (tester) async {
    final v = VaultServer();
    v.fake.on('GET /v1/features', {'modules': {'profile': 'core'}, 'staff': false});
    await tester.runAsync(v.services.launchFeatures.refresh);
    await show(tester, v, const VaultScreen());
    expect(find.textContaining('not available for your account'), findsOneWidget);
    expect(v.sent('PUT /v1/vault/keys/me'), isFalse);
  });
}
