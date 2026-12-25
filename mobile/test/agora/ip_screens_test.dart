import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/ip/check_proof.dart';
import 'package:zulip/agora/ip/clean_title.dart';
import 'package:zulip/agora/ip/files.dart';
import 'package:zulip/agora/ip/ledger.dart';
import 'package:zulip/agora/ip/ledger_agreement.dart';
import 'package:zulip/agora/ip/record.dart';
import 'package:zulip/agora/ip/registry.dart';
import 'package:zulip/agora/ip/registry_new.dart';
import 'package:zulip/agora/ip/seal_detail.dart';
import 'package:zulip/agora/ip/seal_new.dart';
import 'package:zulip/agora/ip/seals.dart';
import 'package:zulip/agora/ip/title_page.dart';
import 'package:zulip/agora/services.dart';
import 'package:zulip/agora/theme.dart';

import 'fake_http.dart';
import 'ip_everything.dart';

/// Every screen with what it needs: its module, what it reads first, and what it looks like with nothing to show.
final _screens = <String, ({Widget Function() build, String module, String? read, String? empty})>{
  'seals': (build: () => const SealsScreen(), module: 'seal', read: 'GET /v1/seal/mine', empty: 'No seals yet'),
  'seal': (build: () => const SealScreen(sealId: 's1'), module: 'seal', read: 'GET /v1/seal/s1', empty: null),
  'new seal': (build: () => const NewSealScreen(), module: 'seal', read: null, empty: null),
  'check a file': (build: () => const CheckProofScreen(), module: 'seal', read: null, empty: null),
  'registry': (build: () => const RegistryScreen(), module: 'ipregistry', read: 'GET /v1/ipregistry/records',
    empty: 'Nothing registered yet'),
  'record': (build: () => const RecordScreen(recordId: 'r1'), module: 'ipregistry', read: 'GET /v1/ipregistry/records/r1',
    empty: null),
  'register': (build: () => const NewItemScreen(), module: 'ipregistry', read: 'GET /v1/ipregistry/settings', empty: null),
  'title': (build: () => const TitleScreen(titleId: 't1'), module: 'ipregistry', read: 'GET /v1/ipregistry/titles/t1',
    empty: null),
  'clean title': (build: () => const CleanTitleScreen(), module: 'cleantitle', read: 'GET /v1/cleantitle/reports',
    empty: 'No checks yet'),
  'new check': (build: () => const NewCheckScreen(), module: 'cleantitle', read: 'GET /v1/ipregistry/titles',
    empty: 'No title to check yet'),
  'report': (build: () => const ReportScreen(reportId: 'p1'), module: 'cleantitle', read: 'GET /v1/cleantitle/reports/p1',
    empty: null),
  'ledger': (build: () => const LedgerScreen(), module: 'ledger', read: 'GET /v1/groups', empty: 'not in a group yet'),
  'agreement': (build: () => const AgreementScreen(agreementId: 'a1'), module: 'ledger',
    read: 'GET /v1/ledger/agreements/a1', empty: null),
};

Widget host(AgoraServices s, Widget child, {Brightness b = Brightness.dark, double textScale = 1}) => AgoraScope(services: s,
  child: MaterialApp(debugShowCheckedModeBanner: false, theme: AgoraBrand.theme(b), home: child,
    builder: (context, w) => MediaQuery(
      data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(textScale)), child: w!)));

Future<AgoraServices> show(WidgetTester tester, FakeBackend fake, Widget child, {Brightness b = Brightness.dark,
    double textScale = 1, Size size = const Size(360, 4000), bool settle = true}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final s = fake.services();
  await s.launchFeatures.refresh();
  await tester.pumpWidget(host(s, child, b: b, textScale: textScale));
  if (settle) await tester.pumpAndSettle();
  return s;
}

void main() {
  setUp(() => ipFiles = FakeFiles());

  for (final MapEntry(key: name, value: it) in _screens.entries) {
    for (final b in Brightness.values) {
      testWidgets('${b.name}: $name has labelled, large, readable controls', (tester) async {
        final semantics = tester.ensureSemantics();
        await show(tester, ipServer(), it.build(), b: b);
        expect(find.text('Try again'), findsNothing);
        expect(find.text('This feature is not available yet.'), findsNothing);
        await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
        await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
        await expectLater(tester, meetsGuideline(textContrastGuideline));
        semantics.dispose();
      });
    }

    testWidgets('$name fits a 320 px phone at twice the text size', (tester) async {
      // Any overflow fails the test by itself.
      await show(tester, ipServer(), it.build(), textScale: 2, size: const Size(320, 640));
      final list = find.byType(Scrollable);
      for (var i = 0; i < 12 && list.evaluate().isNotEmpty; i++) {
        await tester.drag(list.last, const Offset(0, -500), warnIfMissed: false);
        await tester.pumpAndSettle();
      }
    });

    testWidgets('$name loads nothing while its module is off', (tester) async {
      final fake = ipServer(modules: [for (final m in ipModuleNames) if (m != it.module) m]);
      await show(tester, fake, it.build());
      expect(find.text('This feature is not available yet.'), findsOneWidget);
      expect([for (final r in fake.requests) r.url.path], ['/v1/features']);
    });

    final read = it.read;
    if (read == null) continue;

    testWidgets('$name shows that it is loading', (tester) async {
      final fake = HeldBackend();
      ipServer(into: fake);
      final s = fake.services();
      await s.launchFeatures.refresh();
      fake.holding = read;
      tester.view.physicalSize = const Size(360, 2000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(host(s, it.build()));
      await tester.pump();
      expect(find.byType(CircularProgressIndicator), findsWidgets);
      fake.open();
      await tester.pumpAndSettle();
    });

    for (final (status, words) in const [(500, 'Agora had a problem on its side'),
        (403, "You don't have access to this"), (404, "This isn't available any more")]) {
      testWidgets('$name says so on $status and can try again', (tester) async {
        final fake = ipServer();
        final body = fake.routes[read]!;
        var fail = true;
        fake.routes[read] = (r) => fail ? http.Response('', status) : body(r);
        await show(tester, fake, it.build());
        expect(find.textContaining(words), findsOneWidget);
        fail = false;
        await tester.tap(find.text('Try again'));
        await tester.pumpAndSettle();
        expect(find.textContaining(words), findsNothing);
      });
    }

    final empty = it.empty;
    if (empty != null) {
      testWidgets('$name says what it is for when there is nothing', (tester) async {
        await show(tester, ipServer(empty: true), it.build());
        expect(find.textContaining(empty), findsOneWidget);
      });
    }
  }
}
