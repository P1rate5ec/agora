import '../api/agora_models.dart';
import '../links.dart' show AppLink;
import 'deal_screen.dart';
import 'deals_screen.dart';
import 'group_money_screen.dart';
import 'idea_match_screen.dart';
import 'idea_screen.dart';
import 'ideamarket_screen.dart';
import 'lookthenpay_screen.dart';
import 'purchase_screen.dart';
import 'wallet_screen.dart';

/// Where a notification about money, a deal, a purchase or an idea leads; null for every other notification. The
/// screens themselves say so when their module is not open for this member.
AppLink? moneyLink(AgoraNotification n) {
  final d = n.data;
  String? id(String key) => d[key] == null || '${d[key]}'.isEmpty ? null : '${d[key]}';
  final kind = n.kind;
  if (kind.startsWith('escrow')) {
    final deal = id('deal_id');
    // A mediator is not part of the deal and cannot open it: their cases are on the list of deals.
    return deal == null || kind == 'escrow_mediator' ? AppLink(screen: () => const DealsScreen())
      : AppLink(screen: () => DealScreen(dealId: deal));
  }
  switch (kind.split('.').first) {
    case 'payments':
      final group = id('group_id') ?? (id('owner_kind') == 'group' ? id('owner_id') : null);
      return group == null ? AppLink(screen: () => const WalletScreen())
        : AppLink(screen: () => GroupMoneyScreen(groupId: group));
    case 'lookthenpay':
      final purchase = id('purchase_id');
      return purchase == null ? AppLink(screen: () => const LookThenPayScreen())
        : AppLink(screen: () => PurchaseScreen(purchaseId: purchase));
    case 'ideamarket':
      final match = id('match_id'), idea = id('idea_id');
      return match != null ? AppLink(screen: () => IdeaMatchScreen(matchId: match))
        : idea != null ? AppLink(screen: () => IdeaScreen(ideaId: idea))
        : AppLink(screen: () => const IdeaMarketScreen());
  }
  return null;
}
