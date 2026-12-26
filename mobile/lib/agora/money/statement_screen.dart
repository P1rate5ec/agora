import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../services.dart';
import '../theme.dart';
import '../widgets/parts.dart';
import 'kit.dart';
import 'money_text.dart';
import 'paged_list.dart';
import 'payments_api.dart';

const _kinds = {'credit': 'Money added', 'charge': 'Paid for something', 'transfer': 'Moved between wallets',
  'refund': 'Refund to the payer', 'chargeback': 'Taken back by a bank'};

const _topupStates = {'waiting': 'Waiting for the payment', 'paid': 'Added', 'not_completed': 'Not completed',
  'refunded': 'Refunded', 'partly_refunded': 'Partly refunded', 'disputed': 'Questioned at the bank',
  'under_review': 'Agora staff check it'};

/// Every movement of one wallet, newest first, with the balance after each; and the money added to it.
class StatementScreen extends StatelessWidget {
  const StatementScreen({super.key, required this.name, required this.wallet});

  final String name;
  final Wallet wallet;

  @override
  Widget build(BuildContext context) => FeatureGate(feature: Feature.payments, title: 'Statement',
    child: DefaultTabController(length: 2, child: Scaffold(
      appBar: AppBar(title: Text('$name, ${wallet.currency}'), bottom: const TabBar(isScrollable: true, tabAlignment: TabAlignment.start, tabs: [
        Tab(text: 'Movements'), Tab(text: 'Money added')])),
      body: TabBarView(children: [_Movements(wallet), _Topups(wallet)]))));
}

class _Movements extends StatefulWidget {
  const _Movements(this.wallet);

  final Wallet wallet;

  @override
  State<_Movements> createState() => _MovementsState();
}

class _MovementsState extends State<_Movements> with AutomaticKeepAliveClientMixin {
  StatementFilter _filter = const StatementFilter();
  StatementPage? _sum;

  @override
  bool get wantKeepAlive => true;

  void _set({String? direction, String? kind, String? since, String? until}) => setState(() {
    _filter = StatementFilter(direction: direction, kind: kind, since: since, until: until);
    _sum = null;
  });

  Future<void> _days() async {
    final now = DateTime.now();
    final picked = await showDateRangePicker(context: context, firstDate: DateTime(2024), lastDate: now,
      helpText: 'Days to show (UTC)');
    if (picked != null) {
      _set(direction: _filter.direction, kind: _filter.kind, since: dayParam(picked.start), until: dayParam(picked.end));
    }
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final f = _filter;
    final cur = widget.wallet.currency;
    final api = PaymentsApi(AgoraScope.of(context).agora.http);
    final colors = Theme.of(context).extension<AgoraColors>();
    return PagedList<StatementEntry>(query: f, load: (cursor) async {
      final page = await api.statement(widget.wallet.id, filter: f, cursor: cursor);
      if (cursor == null && mounted && identical(f, _filter)) setState(() => _sum = page);
      return (page.entries, page.next);
    }, header: [
      Padding(padding: const EdgeInsets.fromLTRB(16, 12, 16, 4), child: Wrap(spacing: 8, runSpacing: 4, children: [
        for (final (v, label) in const [(null, 'All'), ('in', 'In'), ('out', 'Out')]) ChoiceChip(label: Text(label),
          selected: f.direction == v, onSelected: (_) =>
            _set(direction: v, kind: f.kind, since: f.since, until: f.until)),
        PopupMenuButton<String>(tooltip: 'Type of movement', initialValue: f.kind ?? '',
          onSelected: (v) => _set(direction: f.direction, kind: v.isEmpty ? null : v, since: f.since, until: f.until),
          itemBuilder: (_) => [const PopupMenuItem(value: '', child: Text('Every type')),
            for (final k in _kinds.entries) PopupMenuItem(value: k.key, child: Text(k.value))],
          child: Padding(padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 14),
            child: Text.rich(TextSpan(text: _kinds[f.kind] ?? 'Every type', children: const [WidgetSpan(
              alignment: PlaceholderAlignment.middle, child: Icon(Icons.arrow_drop_down_rounded))])))),
        TextButton(onPressed: _days, child: Text(f.since == null ? 'Any day'
          : '${calendarDay(f.since)} to ${calendarDay(f.until)}')),
        if (!f.isEmpty) TextButton(onPressed: _set, child: const Text('Clear')),
      ])),
      if (_sum case final StatementPage p when p.count > 0) Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16), child: Semantics(liveRegion: true, child: Text(
          '${p.count} ${p.count == 1 ? 'movement' : 'movements'} · in ${moneyText(p.inMinor, cur)}'
          ' · out ${moneyText(p.outMinor, cur)}'))),
    ], row: (context, e, _) => Padding(padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
      child: AmountLine(e.memo.isEmpty ? _kinds[e.kind] ?? e.kind : e.memo, signedMoney(e.amount, e.currency),
        color: e.amount > 0 ? colors?.green : null, strong: true, detail: [if (e.memo.isNotEmpty) _kinds[e.kind] ?? e.kind,
          dateWords(e.createdAt), 'balance ${moneyText(e.balanceAfter, e.currency)}'].join(' · '))),
      empty: f.isEmpty
        ? const EmptyNote(glyph: 'ledger', title: 'No movements yet',
            text: 'Everything that is added, paid or refunded will be listed here.')
        : const EmptyNote(glyph: 'ledger', title: 'Nothing matches', text: 'No movement fits these filters.'),
      footer: const [HelpText('Days are counted in UTC. A file for your records can be downloaded on the Agora website.')]);
  }
}

class _Topups extends StatelessWidget {
  const _Topups(this.wallet);

  final Wallet wallet;

  @override
  Widget build(BuildContext context) {
    final api = PaymentsApi(AgoraScope.of(context).agora.http);
    return PagedList<Topup>(load: (_) async => (await api.topups(wallet.id), null),
      row: (context, t, _) => Padding(padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4), child: AmountLine(
        _topupStates[t.state] ?? 'Being checked', moneyText(t.amount, t.currency), strong: true, detail: [
          t.method == 'crypto' ? 'crypto' : 'card', dateWords(t.createdAt), t.mine ? 'by you' : 'by a member',
          if (t.refunded > 0) '${moneyText(t.refunded, t.currency)} returned', if (t.simulated) 'practice'].join(' · '))),
      empty: const EmptyNote(glyph: 'deposit', title: 'Nothing was added yet',
        text: 'Money is added on the Agora website and shows here.'));
  }
}
