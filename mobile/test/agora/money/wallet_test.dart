import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/money/group_money_screen.dart';
import 'package:zulip/agora/money/payments_api.dart';
import 'package:zulip/agora/money/statement_screen.dart';
import 'package:zulip/agora/money/wallet_screen.dart';

import '../fake_http.dart';
import '../screen_helpers.dart';
import 'money_fixtures.dart';

final _yes = find.byKey(const Key('ask-yes'));

Future<FakeBackend> _open(WidgetTester tester, Widget w, [Map<String, Object?> answers = const {}]) async {
  usePhone(tester);
  final fake = moneyServer();
  for (final e in answers.entries) {
    fake.on('GET /v1/payments${e.key}', e.value);
  }
  await tester.pumpWidget(screen(fake.services(), w));
  await tester.pumpAndSettle();
  return fake;
}

void main() {
  testWidgets('balance, what I owe, practice mode', (tester) async {
    await _open(tester, const WalletScreen());
    expect(find.text('Practice payments: nothing is charged and no real money moves.'), findsOne);
    expect(find.text('12.50\u00a0USD'), findsOne);
    expect(find.text('You pay your share on the Agora website.'), findsOne);
    await tester.scrollUntilVisible(find.text('1,234.50\u00a0USD'), 200, scrollable: find.byType(Scrollable).first);
    await tapShown(tester, find.text('Statement'));
    expect(find.text('My wallet, USD'), findsOne);
  });

  testWidgets('paused, low, and below zero are said in words', (tester) async {
    await _open(tester, const WalletScreen(), {'/config': {...config, 'paused': true},
      '/me/wallets': [wallet(balance: -300), wallet(id: 'w3', balance: 200, currency: 'EUR', low: when)]});
    expect(find.textContaining('Payments are paused'), findsOne);
    await tester.scrollUntilVisible(find.textContaining('running low'), 200, scrollable: find.byType(Scrollable).first);
    expect(find.textContaining('below zero', skipOffstage: false), findsOne);
  });

  testWidgets('the pool failing leaves the wallet', (tester) async {
    usePhone(tester);
    final fake = moneyServer();
    fake.routes['GET /v1/payments/pool'] = (_) => refuse(500, 'x');
    await tester.pumpWidget(screen(fake.services(), const WalletScreen()));
    await tester.pumpAndSettle();
    expect(find.text('What you owe'), findsOne);
    expect(find.text('Shared pool', skipOffstage: false), findsNothing);
  });

  testWidgets('a group from the wallet', (tester) async {
    await _open(tester, const WalletScreen());
    await tapShown(tester, find.text('Bayes club'));
    expect(find.text('Group money'), findsOne);
  });

  testWidgets('statement: filters go to the server, more pages are added', (tester) async {
    final fake = await _open(tester, StatementScreen(name: 'My wallet', wallet: Wallet(wallet())),
      {'/wallets/w1/statement': statement(next: '40')});
    expect(find.text('\u221212.50\u00a0USD'), findsOne);
    expect(find.text('+1,247.00\u00a0USD'), findsOne);
    await tester.tap(find.text('Show more'));
    await tester.pumpAndSettle();
    check(fake.last('GET /v1/payments/wallets/w1/statement').url.queryParameters['cursor']).equals('40');
    await tester.tap(find.widgetWithText(ChoiceChip, 'Out'));
    await tester.pumpAndSettle();
    final q = fake.last('GET /v1/payments/wallets/w1/statement').url.queryParameters;
    check(q['direction']).equals('out');
    check(q.containsKey('cursor')).isFalse();
    await tester.tap(find.text('Clear'));
    await tester.pumpAndSettle();
    check(fake.last('GET /v1/payments/wallets/w1/statement').url.queryParameters.containsKey('direction')).isFalse();
    await tester.tap(find.widgetWithText(Tab, 'Money added'));
    await tester.pumpAndSettle();
    expect(find.textContaining('practice'), findsOne);
  });

  testWidgets('an admin waives a share and asks the pool; each asks first', (tester) async {
    final fake = await _open(tester, const GroupMoneyScreen(groupId: 'g1'));
    fake.on('POST /v1/payments/contributions/c1/waive', <String, Object?>{});
    fake.on('POST /v1/payments/contributions/c1/cover-from-pool', <String, Object?>{});
    expect(find.text('1 of 2 settled', skipOffstage: false), findsOne);
    expect(find.textContaining('covered by you', skipOffstage: false), findsOne);
    await tapShown(tester, find.text('Ask the shared pool'));
    check(count(fake, 'POST /v1/payments/contributions/c1/cover-from-pool')).equals(0);
    await tester.tap(_yes);
    await tester.pumpAndSettle();
    check(count(fake, 'POST /v1/payments/contributions/c1/cover-from-pool')).equals(1);
    await tapShown(tester, find.text('Waive'));
    await tester.tap(_yes);
    await tester.pumpAndSettle();
    check(count(fake, 'POST /v1/payments/contributions/c1/waive')).equals(1);
  });

  testWidgets('pausing a plan: at once, or after a vote', (tester) async {
    final fake = await _open(tester, const GroupMoneyScreen(groupId: 'g1'), {'/groups/g1/wallets':
      groupWallets(vote: true)});
    fake.on('PATCH /v1/payments/plans/p1', {'status': 'proposed', 'proposal_id': 'x'});
    await tapShown(tester, find.text('Pause'));
    expect(find.text('The group votes on it first.'), findsOne);
    await tester.tap(_yes);
    await tester.pumpAndSettle();
    check(fake.lastBody('PATCH /v1/payments/plans/p1')).deepEquals({'active': false});
    expect(find.textContaining('Put to a vote'), findsOne);
  });

  testWidgets('a plain member sees everything and changes nothing', (tester) async {
    await _open(tester, const GroupMoneyScreen(groupId: 'g1'), {'/groups/g1/wallets': groupWallets(manage: false)});
    for (final t in ['Waive', 'Ask the shared pool', 'Pause', 'Resume', 'End plan']) {
      expect(find.text(t, skipOffstage: false), findsNothing);
    }
  });

  testWidgets('an archived group asks for nothing', (tester) async {
    await _open(tester, const GroupMoneyScreen(groupId: 'g1'), {'/groups/g1/wallets': groupWallets(archived: true)});
    expect(find.textContaining('This group is archived'), findsOne);
    expect(find.text('Resume', skipOffstage: false), findsNothing);
    expect(find.text('Ask the shared pool', skipOffstage: false), findsNothing);
  });
}
