/// Every secure-messages screen with something on it: labels, tap sizes and contrast in both themes, and nothing running
/// off a narrow screen at twice the text size.
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/securemsg/api.dart';
import 'package:zulip/agora/securemsg/client.dart';
import 'package:zulip/agora/securemsg/ui/conversation.dart';
import 'package:zulip/agora/securemsg/ui/details.dart';
import 'package:zulip/agora/securemsg/ui/devices.dart';
import 'package:zulip/agora/securemsg/ui/held.dart';
import 'package:zulip/agora/securemsg/ui/inbox.dart';
import 'package:zulip/agora/securemsg/ui/new_conversation.dart';
import 'package:zulip/agora/securemsg/ui/pending.dart';
import 'package:zulip/agora/securemsg/ui/report.dart';
import 'package:zulip/agora/securemsg/ui/settings.dart';
import 'package:zulip/agora/securemsg/ui/setup.dart';

import 'fake_server.dart';
import 'ui_helpers.dart';

const _config = SecureConfig.offline();
Future<void> _nothing() async {}

typedef _Scene = ({SecureDevice device, SecureDevice waiting, String group});

/// What to show, and a text that is there once everything has loaded.
final Map<String, (Widget Function(_Scene), String)> _screens = {
  'inbox': ((s) => InboxScreen(device: s.device, config: _config, note: 'Your messages are back.', onRemoved: _nothing), 'kept aside'),
  'conversation, keys changed': ((s) => ConversationScreen(device: s.device, thread: 'd:u_bob', config: _config), 'Nothing is sent to Bob'),
  'conversation, not sent': ((s) => ConversationScreen(device: s.device, thread: 'd:u_carol', config: _config), 'Try again'),
  'conversation, new member': ((s) => ConversationScreen(device: s.device, thread: s.group, config: _config), 'now in this group'),
  'details': ((s) => DetailsScreen(device: s.device, thread: 'd:u_carol', retentionDays: 14, maxGroup: 10), 'mark verified'),
  'group details': ((s) => DetailsScreen(device: s.device, thread: s.group, retentionDays: 14, maxGroup: 10), 'Remove Bob'),
  'new conversation': ((s) => NewConversationScreen(device: s.device, maxGroup: 10), 'Bob Example'),
  'kept aside': ((s) => HeldScreen(device: s.device, onOpen: (_) {}), 'said to be from'),
  'my devices': ((s) => DevicesScreen(device: s.device, onRemovedThis: _nothing), 'Waiting for you'),
  'settings': ((s) => SecureSettingsScreen(device: s.device, onErased: _nothing), 'Backup'),
  'report': ((s) => ReportScreen(device: s.device, thread: 'd:u_bob', userId: 'u_bob'), 'Messages to show staff'),
  'pending': ((s) => PendingScreen(device: s.waiting, waitHours: 24, onRemoved: _nothing), 'Start over with this phone'),
  'set up': ((s) => Scaffold(body: SetupView(owner: 'u_alice', damaged: 'It cannot be opened.', note: 'Removed.', onReady: (_, _) {})), 'Restore a backup'),
};

void main() {
  Future<_Scene> scene(SecureWorld w) async {
    final bob = await w.member('u_bob'), mine = w.phone('u_alice');
    await w.member('u_carol');
    return w.real(() async {
      final a = await mine.setUp();
      await a.send(await direct(a, 'u_bob'), 'A first message that is long enough to need a second line on a small phone');
      await bob.sync();
      await bob.send('d:u_alice', 'An answer, https://a-very-long-word.example/${'x' * 80}', ttl: 3600);
      final g = await a.startGroup(['u_bob', 'u_carol'], 'Soil lab');
      await a.sync();
      await bob.joinGroup((await bob.invitations()).single);
      w.server.before = (user, path) => user == 'u_alice' && path == '/messages' ? throw const FormatException('lost') : null;
      await a.send(await direct(a, 'u_carol'), 'This one does not arrive').then((_) {}, onError: (Object _) {});
      w.server.before = null;
      final other = await w.phone('u_bob').setUp();
      w.server.devices.firstWhere((d) => d['device_id'] == other.state.deviceId)['state'] = 'active';
      await other.send(await direct(other, 'u_alice'), 'kept aside');
      await a.sync();
      a.state.conversations[g.thread]!.joining = ['u_mallory'];
      a.state.conversations[g.thread]!.members = ['u_bob', 'u_carol'];
      final waiting = await w.phone('u_alice').setUp('Tablet');
      return (device: a, waiting: waiting, group: g.thread);
    });
  }

  for (final MapEntry(key: name, value: (build, ready)) in _screens.entries) {
    testWidgets(name, (tester) async {
      final semantics = tester.ensureSemantics();
      final w = SecureWorld(tester), s = await scene(w), p = w.phones.firstWhere((p) => p.user == 'u_alice');
      for (final b in Brightness.values) {
        await w.open(p, child: build(s), brightness: b, size: const Size(390, 5000));
        await w.until(says(ready));
        await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
        await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
        await expectLater(tester, meetsGuideline(textContrastGuideline));
      }
      // Overflow fails the test by itself.
      for (final size in const [Size(320, 5000), Size(320, 568), Size(430, 932)]) {
        await w.open(p, child: build(s), textScale: 2, size: size);
        if (size.height > 4000) await w.until(says(ready));
        for (var i = 0; i < 20; i++) {
          await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 5)));
          await tester.pump(const Duration(milliseconds: 100));
        }
      }
      // No ids of people, devices or conversations in what is read out or shown.
      for (final t in tester.widgetList<Text>(find.byType(Text))) {
        expect('${t.data ?? t.textSpan?.toPlainText()}', isNot(matches(RegExp(r'\b(u|dev|conv|grp)_\w'))));
      }
      semantics.dispose();
    });
  }

  testWidgets('writing with the keyboard open, a small phone and twice the text size', (tester) async {
    final w = SecureWorld(tester), s = await scene(w), p = w.phones.firstWhere((p) => p.user == 'u_alice');
    tester.view.viewInsets = const FakeViewPadding(bottom: 260);
    await w.open(p, child: ConversationScreen(device: s.device, thread: 'd:u_carol', config: _config), textScale: 2, size: const Size(320, 568));
    await w.type(k('secure-body'), 'Still possible');
    await tester.ensureVisible(k('secure-send'));
    await tester.pump();
    await w.tap(k('secure-send'));
    await w.wait(() => tester.widget<TextField>(find.byType(TextField).first).controller!.text.isEmpty);
  });
}
