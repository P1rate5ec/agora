import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../services.dart';
import '../widgets/parts.dart';
import 'deal_record.dart';
import 'deal_screen.dart';
import 'deal_words.dart';
import 'deals_api.dart';
import 'kit.dart';
import 'mediator_cases.dart';
import 'money_text.dart';
import 'paged_list.dart';

/// Your deals: what waits for you first, then the rest, then what is finished.
class DealsScreen extends StatelessWidget {
  const DealsScreen({super.key});

  @override
  Widget build(BuildContext context) => const FeatureGate(feature: Feature.escrow, title: 'Deals', child: _Deals());
}

class _Deals extends StatefulWidget {
  const _Deals();

  @override
  State<_Deals> createState() => _DealsState();
}

class _DealsState extends State<_Deals> {
  bool _over = false;

  Future<(List<DealRow>, List<MediatorCase>, List<FeeLine>)> _load(DealsApi api) async {
    final deals = api.deals();
    // Only some members were ever asked to decide; their list must not break everyone's page.
    final cases = api.mediatorCases().then((c) => c, onError: (Object _) => <MediatorCase>[]);
    final fees = api.fees().then((f) => f, onError: (Object _) => <FeeLine>[]);
    await Future.wait<Object?>([deals, cases, fees]);
    return (await deals, await cases, await fees);
  }

  @override
  Widget build(BuildContext context) {
    final api = DealsApi(AgoraScope.of(context).agora.http);
    return Scaffold(appBar: AppBar(title: const Text('Deals')), body: PageLoader<(List<DealRow>, List<MediatorCase>, List<FeeLine>)>(
      load: () => _load(api),
      builder: (context, data, reload) {
        final (all, cases, fees) = data;
        bool over(DealRow d) => dealsOver.contains(d.state);
        final shown = [for (final d in all) if (over(d) == _over) d];
        final mine = [for (final d in shown) if (d.yourTurn && !_over) d];
        final rest = [for (final d in shown) if (!mine.contains(d)) d];
        Widget row(DealRow d) => RowCard(title: d.title, amount: moneyText(d.total, d.currency),
          tags: [if (mine.contains(d)) const StateTag('Your turn', accent: true), StateTag(dealState(d.state))],
          footer: Text([switch (d.role) {
            'buyer' => 'You pay ${d.withName}', 'seller' => 'You work for ${d.withName}',
            _ => 'You are the arbiter' }.trim(), if (d.forGroup && d.role == 'buyer') 'for your group',
            dateWords(d.updatedAt)].where((s) => s.isNotEmpty).join(' · ')),
          onTap: () async {
            await openScreen(context, DealScreen(dealId: d.id));
            await reload();
          });
        return [
          MediatorCases(cases, reload: reload),
          if (all.isEmpty) const EmptyNote(glyph: 'deposit', title: 'No deals yet', text: 'A deal writes down who does '
            'what, by when and for how much. Both sides sign, the buyer pays, and the seller is paid when the work is '
            'accepted.')
          else ...[
            Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 0), child: Wrap(spacing: 8, children: [
              for (final v in const [false, true]) ChoiceChip(
                label: Text('${v ? 'Finished' : 'Open'} (${all.where((d) => over(d) == v).length})'),
                selected: _over == v, onSelected: (_) => setState(() => _over = v)),
            ])),
            if (shown.isEmpty) HelpText(_over ? 'Nothing finished yet.' : 'No open deal.'),
            if (mine.isNotEmpty) const SectionTitle('Waiting for you'),
            for (final d in mine) row(d),
            if (rest.isNotEmpty) SectionTitle(_over ? 'Finished' : mine.isEmpty ? 'Open deals' : 'Waiting for others'),
            for (final d in rest) row(d),
          ],
          if (fees.isNotEmpty) FeeLines(fees, named: true, lead: 'What Agora keeps of card deals you were paid for. '
            '${openFees(fees).isEmpty ? 'Nothing is open.' : '${openFees(fees)} open. Do not pay before you have an invoice from Agora.'}'),
          const MoneySection(children: [OnTheWebsite('A new deal is written on the Agora website.')]),
        ];
      }));
  }
}
