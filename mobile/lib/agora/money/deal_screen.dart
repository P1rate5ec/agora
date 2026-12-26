import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../services.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'deal_arbiter.dart';
import 'deal_dispute.dart';
import 'deal_part.dart';
import 'deal_record.dart';
import 'deal_steps.dart';
import 'deal_terms.dart';
import 'deal_words.dart';
import 'deals_api.dart';
import 'kit.dart';
import 'money_text.dart';
import 'paged_list.dart';

/// One deal on one page: what happens next comes first, then what you can do, the terms, and the record.
class DealScreen extends StatelessWidget {
  const DealScreen({super.key, required this.dealId});

  final String dealId;

  @override
  Widget build(BuildContext context) =>
    FeatureGate(feature: Feature.escrow, title: 'Deals', child: _DealPage(dealId));
}

typedef _Data = ({Deal deal, List<DealEvent>? history, List<Receipt>? receipts, int rounds});

class _DealPage extends StatelessWidget {
  const _DealPage(this.dealId);

  final String dealId;

  static Future<T?> _orNull<T>(Future<T> f) => f.then<T?>((v) => v, onError: (Object _) => null);

  Future<_Data> _load(DealsApi api) async {
    final deal = await api.deal(dealId);
    final moved = !beforePayment.contains(deal.state);
    // The record around the deal must not keep the deal itself from showing.
    final history = _orNull(api.history(dealId)), rounds = _orNull(api.maxChangeRounds());
    final receipts = moved ? _orNull(api.receipts(dealId)) : Future.value(const <Receipt>[]);
    return (deal: deal, history: await history, receipts: await receipts, rounds: await rounds ?? 3);
  }

  @override
  Widget build(BuildContext context) {
    final api = DealsApi(AgoraScope.of(context).agora.http);
    return Scaffold(appBar: AppBar(title: const Text('Deal')), body: PageLoader<_Data>(
      load: () => _load(api), builder: (context, data, reload) {
        final deal = data.deal;
        final part = DealPart(deal: deal, api: api, reload: reload);
        final next = nextOf(deal);
        final pre = beforePayment.contains(deal.state);
        final steps = StepsPart(part, maxRounds: data.rounds);
        void gone() {
          if (context.mounted) Navigator.maybePop(context);
        }
        final other = deal.role == 'seller' ? deal.buyerName : deal.sellerName;
        return [
          MoneySection(children: [
            Semantics(header: true, child: Text(deal.title, style: Theme.of(context).textTheme.titleLarge)),
            Text(moneyText(deal.total, deal.currency), style: Theme.of(context).textTheme.titleMedium),
            Wrap(children: [StateTag(dealState(deal.state))]),
            Quiet('${switch (deal.role) {
              'buyer' => '${deal.buyerGroupId == null ? 'You pay' : 'Your group ${deal.buyerName} pays'} ${deal.sellerName}',
              'seller' => 'You work for ${deal.buyerName}',
              _ => 'You are the arbiter between ${deal.buyerName} and ${deal.sellerName}' }}. ${railWords(deal)}.'),
          ]),
          NextCard(title: next.title, text: next.text, mine: next.mine, children: [
            if (deal.state == 'draft' && deal.party) Buttons([FilledButton(child: const Text('Send to the other side'),
              onPressed: () => part.ask(context, title: 'Send this deal to $other?', yes: 'Send', done: 'Sent.',
                body: (_, _) => [Text('$other is told and can read the terms, sign them or suggest changes. You sign '
                  'separately.')], run: () => api.propose(deal.id)))]),
          ]),
          if (deal.role == 'arbiter' && deal.arbiterStatus == 'nominated' && pre) ArbiterAnswer(part, gone: gone),
          if (deal.role == 'arbiter' && deal.state == 'disputed' && deal.dispute?.decider == 'arbiter')
            ArbiterDecision(part),
          if (deal.offer != null && deal.party && paidStates.contains(deal.state)) OfferPart(part),
          if (deal.state != 'cancelled') MoneySection(title: 'Progress', children: [_path(deal)]),
          if (!pre && deal.state != 'cancelled') steps,
          if (deal.dispute != null) DisputePart(part),
          TermsPart(part),
          if (deal.role == 'seller' && deal.fees.isNotEmpty) FeeLines(deal.fees, lead: feeHow(deal)),
          if (pre || deal.state == 'cancelled') steps,
          ArbiterPart(part, gone: gone),
          if (deal.party && paidStates.contains(deal.state)) EndPart(part),
          if (deal.party && pre) MoneySection(children: [Buttons([OutlinedButton(onPressed: () => _cancel(context, part),
            child: Text(deal.state == 'draft' ? 'Discard the draft' : 'Cancel the deal'))])]),
          if (data.receipts == null || data.receipts!.isNotEmpty) ReceiptsPart(deal, data.receipts),
          HistoryPart(deal, data.history),
          Padding(padding: const EdgeInsets.symmetric(horizontal: 8), child: ReportContent.any([
            ReportPart('escrow:deal', deal.id, 'the agreement'),
            for (final m in deal.steps) ReportPart('escrow:milestone', m.id, 'step ${m.position + 1}')])),
          if (deal.notice.isNotEmpty) HelpText(deal.notice),
        ];
      }));
  }

  Widget _path(Deal deal) {
    const words = ['Terms', 'Signed by both', 'Paid by the buyer', 'Work and review', 'Done'];
    final at = switch (deal.state) {
      'draft' || 'proposed' => 0, 'accepted' || 'funding_held' => 2, 'funded' || 'in_progress' || 'disputed' => 3,
      'settling' => 4, _ => 5 };
    return Timeline([for (final (i, w) in words.indexed) (w, i == at ? dealState(deal.state) : '',
      i < at ? PathState.done : i > at ? PathState.ahead
        : deal.state == 'disputed' ? PathState.stopped : PathState.now)]);
  }

  Future<void> _cancel(BuildContext context, DealPart part) {
    final draft = part.deal.state == 'draft';
    var why = '';
    return part.ask(context, title: draft ? 'Discard this draft?' : 'Cancel this deal?',
      yes: draft ? 'Discard it' : 'Cancel the deal', no: 'Keep it', danger: true, done: 'Cancelled.', body: (_, _) => [
        Text('Nobody has paid yet, so nobody owes anything. A cancelled deal cannot be opened again.'
          '${part.deal.keysFixed ? ' If coins were already sent to the address, they can be returned on the Agora website.'
            : ''}'),
        if (!draft) WordsField(label: 'Your reason (optional)', max: 500, lines: 2,
          onChanged: (v) => why = v),
      ], run: () => part.api.cancel(part.deal.id, why.trim()));
  }
}
