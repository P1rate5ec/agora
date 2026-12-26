import 'package:material_ui/material_ui.dart';

import 'deal_words.dart';
import 'deals_api.dart';
import 'kit.dart';
import 'money_text.dart';

const _kinds = {'funding': 'Paid by the buyer', 'release': 'Paid to the seller', 'refund': 'Back to the buyer'};
const _states = {'paid': 'done', 'confirmed': 'done', 'broadcast': 'sent, waiting for the network',
  'pending': 'on its way', 'sent': 'on its way', 'failed': 'failed', 'returned': 'returned by the bank',
  'retried': 'failed, sent again'};

/// Every movement of the money.
class ReceiptsPart extends StatelessWidget {
  const ReceiptsPart(this.deal, this.receipts, {super.key});

  final Deal deal;
  final List<Receipt>? receipts;

  @override
  Widget build(BuildContext context) => MoneySection(title: 'Money movements', glyph: 'pay', children: [
    if (receipts == null) const Quiet('The money movements could not be loaded. Pull down to try again.'),
    for (final r in receipts ?? const <Receipt>[]) AmountLine(_kinds[r.kind] ?? capital(r.kind.replaceAll('_', ' ')),
      moneyText(r.amount, r.currency), detail: [
        if (deal.steps.length > 1) for (final m in deal.steps) if (m.id == r.stepId) 'Step ${m.position + 1}',
        _states[r.status] ?? r.status, timeWords(r.at),
        if (r.fee > 0) 'Agora fee ${moneyText(r.fee, r.currency)}${r.feeInvoiced ? ', billed separately' : ''}',
        if (r.networkFee > 0) 'network fee ${moneyText(r.networkFee, r.currency)}',
      ].where((s) => s.isNotEmpty).join(' · ')),
  ]);
}

/// What happened, newest first.
class HistoryPart extends StatefulWidget {
  const HistoryPart(this.deal, this.events, {super.key});

  final Deal deal;
  final List<DealEvent>? events;

  @override
  State<HistoryPart> createState() => _HistoryPartState();
}

class _HistoryPartState extends State<HistoryPart> {
  static const _few = 5;
  bool _all = false;

  @override
  Widget build(BuildContext context) {
    final events = widget.events?.reversed.toList();
    return MoneySection(title: 'History', glyph: 'transmit', children: [
      if (events == null) const Quiet('The history could not be loaded. Pull down to try again.'),
      if (events != null && events.isEmpty) const Quiet('Nothing yet.'),
      for (final e in (events ?? const <DealEvent>[]).take(_all ? 100000 : _few)) MergeSemantics(child: Column(
        crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(eventWords(e)), Quiet(eventDetail(e, widget.deal))])),
      if (events != null && events.length > _few && !_all) Buttons([TextButton(
        onPressed: () => setState(() => _all = true), child: Text('Show all ${events.length}'))]),
      const Quiet('The full record, with signatures and dates, can be downloaded on the Agora website.'),
    ]);
  }
}

/// Agora's fee lines: of one deal, or (on the list of deals) of everything the member has sold.
class FeeLines extends StatelessWidget {
  const FeeLines(this.lines, {super.key, required this.lead, this.named = false});

  final List<FeeLine> lines;
  final String lead;

  /// Name the deal on each line.
  final bool named;

  @override
  Widget build(BuildContext context) => MoneySection(title: "Agora's fee", glyph: 'pay', lead: lead, children: [
    for (final f in lines) AmountLine(named ? f.dealTitle : 'Fee', moneyText(f.amount, f.currency), detail: [
      feeStates[f.status] ?? f.status, dateWords(f.at), if (f.invoice case final String n) 'invoice $n',
    ].where((s) => s.isNotEmpty).join(' · ')),
  ]);
}
