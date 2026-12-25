import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart' show ValueKey;
import 'package:zulip/agora/api/agora_models.dart';
import 'package:zulip/agora/features/features_hub.dart';
import 'package:zulip/agora/links.dart';
import 'package:zulip/agora/money/deal_screen.dart';
import 'package:zulip/agora/money/deals_screen.dart';
import 'package:zulip/agora/money/group_money_screen.dart';
import 'package:zulip/agora/money/idea_match_screen.dart';
import 'package:zulip/agora/money/idea_screen.dart';
import 'package:zulip/agora/money/ideamarket_screen.dart';
import 'package:zulip/agora/money/lookthenpay_screen.dart';
import 'package:zulip/agora/money/purchase_screen.dart';
import 'package:zulip/agora/money/wallet_screen.dart';

import '../screen_helpers.dart';
import 'money_fixtures.dart';

Object? _to(String kind, [Map<String, Object?> data = const {}]) => linkFor(AgoraNotification.fromJson({'id': 'n1',
  'kind': kind, 'source': 'agora', 'title': 't', 'data': data}))?.screen?.call();

void main() {
  test('every money notification opens its own screen', () {
    for (final k in ['escrow_proposed', 'escrow_delivered', 'escrow_disputed', 'escrow_payout_failed']) {
      check(_to(k, {'deal_id': 'd1'})).isA<DealScreen>().has((s) => s.dealId, 'deal').equals('d1');
    }
    // A mediator cannot open the deal: their cases are on the list.
    check(_to('escrow_mediator', {'deal_id': 'd1'})).isA<DealsScreen>();
    check(_to('escrow_anything')).isA<DealsScreen>();
    check(_to('payments.contribution_due', {'group_id': 'g1'})).isA<GroupMoneyScreen>()
      .has((s) => s.groupId, 'group').equals('g1');
    check(_to('payments.wallet_low', {'wallet_id': 'w', 'owner_kind': 'group', 'owner_id': 'g2'}))
      .isA<GroupMoneyScreen>().has((s) => s.groupId, 'group').equals('g2');
    check(_to('payments.wallet_low', {'wallet_id': 'w', 'owner_kind': 'user', 'owner_id': 'u1'})).isA<WalletScreen>();
    check(_to('payments.refunded', {'checkout_id': 'c', 'wallet_id': 'w'})).isA<WalletScreen>();
    check(_to('lookthenpay.deposited', {'purchase_id': 'b1'})).isA<PurchaseScreen>()
      .has((s) => s.purchaseId, 'purchase').equals('b1');
    check(_to('lookthenpay.other')).isA<LookThenPayScreen>();
    check(_to('ideamarket.interest', {'match_id': 'k1', 'idea_id': 'i1'})).isA<IdeaMatchScreen>()
      .has((s) => s.matchId, 'match').equals('k1');
    check(_to('ideamarket.scored', {'idea_id': 'i1'})).isA<IdeaScreen>().has((s) => s.ideaId, 'idea').equals('i1');
    check(_to('ideamarket.other')).isA<IdeaMarketScreen>();
  });

  testWidgets('the Tools list shows exactly the modules that are on', (tester) async {
    const tiles = {'payments': 'Wallet', 'escrow': 'Deals', 'lookthenpay': 'Look Then Pay',
      'ideamarket': 'Idea Market'};
    for (final on in [<String>[], for (final m in moneyModules) [m], moneyModules]) {
      useTallPhone(tester);
      final s = moneyServer(modules: on).services();
      await s.launchFeatures.refresh();
      await tester.pumpWidget(screen(s, FeaturesHub(key: ValueKey(on.length == 1 ? on.single : on.length))));
      await tester.pumpAndSettle();
      for (final e in tiles.entries) {
        expect(find.text(e.value), on.contains(e.key) ? findsOne : findsNothing, reason: '$on ${e.key}');
      }
    }
  });
}
