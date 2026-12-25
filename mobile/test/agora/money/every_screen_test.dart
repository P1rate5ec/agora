import 'dart:convert';
import 'dart:io';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/money/deal_screen.dart';
import 'package:zulip/agora/money/deals_screen.dart';
import 'package:zulip/agora/money/group_money_screen.dart';
import 'package:zulip/agora/money/idea_form.dart';
import 'package:zulip/agora/money/idea_match_screen.dart';
import 'package:zulip/agora/money/idea_screen.dart';
import 'package:zulip/agora/money/ideamarket_api.dart';
import 'package:zulip/agora/money/ideamarket_screen.dart';
import 'package:zulip/agora/money/listing_screen.dart';
import 'package:zulip/agora/money/lookthenpay_screen.dart';
import 'package:zulip/agora/money/payments_api.dart';
import 'package:zulip/agora/money/purchase_screen.dart';
import 'package:zulip/agora/money/statement_screen.dart';
import 'package:zulip/agora/money/wallet_screen.dart';
import 'package:zulip/agora/services.dart';
import 'package:zulip/agora/theme.dart';

import '../screen_helpers.dart';
import 'money_fixtures.dart';

/// The route each screen depends on: when it fails, the screen says so.
typedef _Case = ({Widget Function() build, String main, String module, String shows});

final Map<String, _Case> _screens = {
  'wallet': (build: () => const WalletScreen(), main: '/payments/me/wallets', module: 'payments', shows: 'My wallet'),
  'statement': (build: () => StatementScreen(name: 'My wallet', wallet: Wallet(wallet())),
    main: '/payments/wallets/w1/statement', module: 'payments', shows: 'Shared server, December 2026'),
  'group money': (build: () => const GroupMoneyScreen(groupId: 'g1'), main: '/payments/groups/g1/wallets',
    module: 'payments', shows: 'Who has paid'),
  'deals': (build: () => const DealsScreen(), main: '/escrow/deals', module: 'escrow', shows: 'Waiting for you'),
  for (final id in const ['d1', 'review', 'deliver', 'dispute', 'decide']) 'deal $id': (
    build: () => DealScreen(dealId: id), main: '/escrow/deals/$id', module: 'escrow',
    shows: 'Re-analyse the soil core dataset'),
  'look then pay': (build: () => const LookThenPayScreen(), main: '/lookthenpay/listings', module: 'lookthenpay',
    shows: 'Plankton counts, six stations'),
  'listing': (build: () => const ListingScreen(listingId: 'l1'), main: '/lookthenpay/listings/l1',
    module: 'lookthenpay', shows: 'How buying works'),
  'my listing': (build: () => const ListingScreen(listingId: 'l2'), main: '/lookthenpay/listings/l2',
    module: 'lookthenpay', shows: 'Your listing'),
  'purchase': (build: () => const PurchaseScreen(purchaseId: 'b1'), main: '/lookthenpay/purchases/b1',
    module: 'lookthenpay', shows: 'Ready to check'),
  'idea market': (build: () => const IdeaMarketScreen(), main: '/ideamarket/ideas', module: 'ideamarket',
    shows: 'Self-healing field notebooks'),
  'idea': (build: () => const IdeaScreen(ideaId: 'i1'), main: '/ideamarket/ideas/i1', module: 'ideamarket',
    shows: 'You have a match on this idea'),
  'my idea': (build: () => const IdeaScreen(ideaId: 'i2'), main: '/ideamarket/ideas/i2', module: 'ideamarket',
    shows: 'Your idea'),
  'match': (build: () => const IdeaMatchScreen(matchId: 'k1'), main: '/ideamarket/matches/k1', module: 'ideamarket',
    shows: 'Read the agreement and sign'),
  'signed match': (build: () => const IdeaMatchScreen(matchId: 'k2'), main: '/ideamarket/matches/k2',
    module: 'ideamarket', shows: 'Both of you have signed'),
};

/// Screens that ask the server for nothing before the member does something.
final Map<String, Widget Function()> _forms = {
  'post an idea': () => const IdeaFormScreen(),
  'edit an idea': () => IdeaFormScreen(was: Idea(myIdea())),
};

Widget _themed(AgoraServices s, Widget child, Brightness b, double text) => AgoraScope(services: s, child: MaterialApp(
  theme: AgoraBrand.theme(b), home: child, builder: (context, w) => MediaQuery(
    data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(text)), child: w!)));

/// Scrolls down until [text] is there.
Future<void> _find(WidgetTester tester, String text) async {
  var seen = false;
  await _down(tester, () => seen = seen || find.text(text).evaluate().isNotEmpty);
  check(because: text, seen).isTrue();
}

Future<void> _down(WidgetTester tester, void Function() look) async {
  look();
  final vertical = find.byWidgetPredicate((w) => w is Scrollable && w.axisDirection == AxisDirection.down);
  if (vertical.evaluate().isEmpty) return;
  for (var i = 0; i < 40; i++) {
    final at = tester.state<ScrollableState>(vertical.first).position;
    if (at.pixels >= at.maxScrollExtent) break;
    at.jumpTo((at.pixels + 400).clamp(0, at.maxScrollExtent));
    await tester.pump(const Duration(milliseconds: 100));
    look();
  }
}

void main() {
  for (final MapEntry(key: name, value: c) in _screens.entries) {
    testWidgets('$name: loads, then shows; the refresh works', (tester) async {
      usePhone(tester);
      final fake = moneyServer();
      final s = fake.services();
      await s.launchFeatures.refresh();
      await tester.pumpWidget(screen(s, c.build()));
      expect(find.byType(CircularProgressIndicator), findsWidgets);
      await tester.pumpAndSettle();
      await _find(tester, c.shows);
      expect(find.byType(CircularProgressIndicator), findsNothing);
    });

    for (final status in [500, 403, 404]) {
      testWidgets('$name: $status is said plainly, with a way to try again', (tester) async {
        usePhone(tester);
        final fake = moneyServer();
        final good = fake.routes['GET /v1${c.main}']!;
        fake.routes['GET /v1${c.main}'] = (_) => refuse(status, 'Not for you.');
        final s = fake.services();
        await s.launchFeatures.refresh();
        await tester.pumpWidget(screen(s, c.build()));
        await tester.pumpAndSettle();
        expect(find.text(c.shows), findsNothing);
        await tester.ensureVisible(find.widgetWithText(FilledButton, 'Try again'));
        await tester.pumpAndSettle();
        fake.routes['GET /v1${c.main}'] = good;
        await tester.tap(find.widgetWithText(FilledButton, 'Try again'));
        await tester.pumpAndSettle();
        await _find(tester, c.shows);
      });
    }

    testWidgets('$name: hidden while its module is off, and asks the module nothing', (tester) async {
      usePhone(tester);
      final fake = moneyServer(modules: [for (final m in moneyModules) if (m != c.module) m]);
      await tester.pumpWidget(screen(fake.services(), c.build()));
      await tester.pumpAndSettle();
      expect(find.textContaining('is not open for your account'), findsOne);
      check(calls(fake).where((r) => r.contains('/${c.module}/'))).isEmpty();
    });
  }

  for (final MapEntry(key: name, value: build) in {for (final e in _screens.entries) e.key: e.value.build, ..._forms}
      .entries) {
    for (final b in Brightness.values) {
      testWidgets('$name: fits 320 px at twice the text size, ${b.name}', (tester) async {
        tester.view.physicalSize = const Size(320, 640) * 2;
        tester.view.devicePixelRatio = 2;
        addTearDown(tester.view.reset);
        final s = moneyServer().services();
        await s.launchFeatures.refresh();
        await tester.pumpWidget(_themed(s, build(), b, 2));
        await tester.pumpAndSettle();
        await _down(tester, () => check(tester.takeException()).isNull());
      });
    }
  }

  testWidgets('a push that opens a screen before the features are known waits for them', (tester) async {
    usePhone(tester);
    final fake = moneyServer();
    await tester.pumpWidget(screen(fake.services(), const DealScreen(dealId: 'd1')));
    await tester.pump();
    expect(find.textContaining('is not open'), findsNothing);
    await tester.pumpAndSettle();
    expect(find.text('Re-analyse the soil core dataset'), findsOne);
  });

  testWidgets('when access ends, a refresh takes the content away', (tester) async {
    usePhone(tester);
    final fake = moneyServer();
    await tester.pumpWidget(screen(fake.services(), const DealScreen(dealId: 'd1')));
    await tester.pumpAndSettle();
    fake.routes['GET /v1/escrow/deals/d1'] = (_) => refuse(404, 'deal not found');
    await tester.fling(find.byType(ListView).first, const Offset(0, 400), 1000);
    await tester.pumpAndSettle();
    expect(find.text('Re-analyse the soil core dataset'), findsNothing);
  });

  testWidgets('a refresh that only fails to connect leaves the page', (tester) async {
    usePhone(tester);
    final fake = moneyServer();
    await tester.pumpWidget(screen(fake.services(), const DealScreen(dealId: 'd1')));
    await tester.pumpAndSettle();
    fake.routes['GET /v1/escrow/deals/d1'] = (_) => throw http.ClientException('offline');
    await tester.fling(find.byType(ListView).first, const Offset(0, 400), 1000);
    await tester.pumpAndSettle();
    expect(find.text('Re-analyse the soil core dataset'), findsOne);
    expect(find.byType(SnackBar), findsOne);
  });

  group('empty', () {
    Future<void> shows(WidgetTester tester, Widget w, String text, Map<String, Object?> answers, {String? tab}) async {
      usePhone(tester);
      final fake = moneyServer();
      for (final e in answers.entries) {
        fake.on('GET /v1${e.key}', e.value);
      }
      await tester.pumpWidget(screen(fake.services(), w));
      await tester.pumpAndSettle();
      if (tab != null) {
        await tester.ensureVisible(find.widgetWithText(Tab, tab));
        await tester.tap(find.widgetWithText(Tab, tab));
        await tester.pumpAndSettle();
      }
      expect(find.text(text, skipOffstage: false), findsOne);
    }
    final none = page(const []);
    testWidgets('wallet owes nothing', (t) => shows(t, const WalletScreen(), 'Nothing. Every share is settled.',
      {'/payments/me/contributions': const <Object>[]}));
    testWidgets('statement', (t) => shows(t, StatementScreen(name: 'My wallet', wallet: Wallet(wallet())),
      'No movements yet', {'/payments/wallets/w1/statement': {...statement(), 'entries': const <Object>[], 'count': 0}}));
    testWidgets('money added', (t) => shows(t, StatementScreen(name: 'My wallet', wallet: Wallet(wallet())),
      'Nothing was added yet', {'/payments/wallets/w1/topups': const <Object>[]}, tab: 'Money added'));
    testWidgets('deals', (t) => shows(t, const DealsScreen(), 'No deals yet', {'/escrow/deals': const <Object>[]}));
    testWidgets('listings', (t) => shows(t, const LookThenPayScreen(), 'No listings yet',
      {'/lookthenpay/listings': none}));
    testWidgets('buying', (t) => shows(t, const LookThenPayScreen(), 'You have not bought anything',
      {'/lookthenpay/purchases': none}, tab: 'Buying'));
    testWidgets('selling', (t) => shows(t, const LookThenPayScreen(), 'No sales yet',
      {'/lookthenpay/purchases': none}, tab: 'Selling'));
    testWidgets('ideas', (t) => shows(t, const IdeaMarketScreen(), 'No ideas yet', {'/ideamarket/ideas': none}));
    testWidgets('my ideas', (t) => shows(t, const IdeaMarketScreen(), 'You have not posted an idea',
      {'/ideamarket/ideas': none}, tab: 'Mine'));
    testWidgets('matches', (t) => shows(t, const IdeaMarketScreen(), 'No matches yet',
      {'/ideamarket/matches': none}, tab: 'Matches'));
    testWidgets('matching off', (t) => shows(t, const IdeaMarketScreen(), 'Matching is not open yet',
      {'/ideamarket/matches': refuse(404, 'feature not enabled')}, tab: 'Matches'));
    testWidgets('my scores', (t) => shows(t, const IdeaMarketScreen(), 'You have not scored an idea',
      {'/ideamarket/scores/mine': none}, tab: 'My scores'));
  });

  group('store rules: the app sells nothing', () {
    /// Words on a button that would start or steer to a purchase.
    final buying = RegExp(r'^(buy\b|pay\b(?! out)|top up|add money|fund|check ?out|ask for the file|subscribe|donate)',
      caseSensitive: false);

    for (final MapEntry(key: name, value: c) in _screens.entries) {
      testWidgets('$name has no button that pays', (tester) async {
        usePhone(tester);
        final s = moneyServer().services();
        await tester.pumpWidget(screen(s, c.build()));
        await tester.pumpAndSettle();
        await _down(tester, () {
          for (final b in find.byWidgetPredicate((w) => w is ButtonStyleButton || w is InkWell).evaluate()) {
            for (final t in find.descendant(of: find.byWidget(b.widget), matching: find.byType(Text)).evaluate()) {
              check(because: name, (t.widget as Text).data ?? '').not((x) => x.contains(buying));
            }
          }
        });
      });
    }

    test('no code calls a paying route or opens a web page', () {
      final files = [for (final f in Directory('lib/agora/money').listSync(recursive: true)) if (f is File) f];
      check(files.length).isGreaterThan(20);
      for (final f in files) {
        final code = const LineSplitter().convert(f.readAsStringSync())
          .where((l) => !l.trimLeft().startsWith('//')).join('\n');
        for (final bad in ['/checkout', '/fund', 'pay-from-wallet', '/purchase\'', '/simulate', '/seller-account',
            '/payout-address', '/pubkey', '/cosign', '/deal\'', 'url_launcher', 'launchUrl', 'http://', 'https://']) {
          check(because: '${f.path}: $bad', code.contains(bad)).isFalse();
        }
      }
    });
  });

}
