import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../services.dart';
import '../widgets/parts.dart';
import 'kit.dart';
import 'listing_screen.dart';
import 'lookthenpay_api.dart';
import 'lookthenpay_words.dart';
import 'money_text.dart';
import 'paged_list.dart';
import 'purchase_screen.dart';

/// Look Then Pay: files whose claims a machine checks before the seller is paid. Browse, Buying, Selling.
class LookThenPayScreen extends StatelessWidget {
  const LookThenPayScreen({super.key});

  @override
  Widget build(BuildContext context) => FeatureGate(feature: Feature.lookThenPay, title: 'Look Then Pay',
    child: DefaultTabController(length: 3, child: Scaffold(
      appBar: AppBar(title: const Text('Look Then Pay'), bottom: const TabBar(isScrollable: true,
        tabAlignment: TabAlignment.start, tabs: [Tab(text: 'Browse'), Tab(text: 'Buying'), Tab(text: 'Selling')])),
      body: const TabBarView(children: [_Browse(), _Buying(), _Selling()]))));
}

LookThenPayApi _api(BuildContext context) => LookThenPayApi(AgoraScope.of(context).agora.http);

class _Browse extends StatefulWidget {
  const _Browse();

  @override
  State<_Browse> createState() => _BrowseState();
}

class _BrowseState extends State<_Browse> with AutomaticKeepAliveClientMixin {
  final _text = TextEditingController();
  Timer? _wait;
  String _q = '', _kind = '', _sort = 'new';

  @override
  bool get wantKeepAlive => true;

  @override
  void dispose() {
    _wait?.cancel();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final api = _api(context);
    final names = Names(AgoraScope.of(context));
    return PagedList<Listing>(query: (_q, _kind, _sort),
      load: (cursor) => api.listings(q: _q, kind: _kind, sort: _sort, cursor: cursor),
      header: [
        Padding(padding: const EdgeInsets.fromLTRB(16, 16, 16, 8), child: TextField(controller: _text, maxLength: 200,
          textInputAction: TextInputAction.search,
          decoration: const InputDecoration(labelText: 'Search listings', counterText: ''),
          onChanged: (t) {
            _wait?.cancel();
            _wait = Timer(const Duration(milliseconds: 350), () => setState(() => _q = t.trim()));
          })),
        Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: Wrap(spacing: 8, children: [
          for (final e in {'': 'All', ...kindWords}.entries) ChoiceChip(label: Text(e.value), selected: _kind == e.key,
            onSelected: (_) => setState(() => _kind = e.key)),
        ])),
        Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: DropdownButtonFormField<String>(
          initialValue: _sort, isExpanded: true, decoration: const InputDecoration(labelText: 'Order'), items: const [
            DropdownMenuItem(value: 'new', child: Text('Newest first')),
            DropdownMenuItem(value: 'price_low', child: Text('Lowest price first')),
            DropdownMenuItem(value: 'price_high', child: Text('Highest price first')),
          ], onChanged: (v) => setState(() => _sort = v ?? 'new'))),
      ],
      empty: _q.isEmpty && _kind.isEmpty
        ? const EmptyNote(glyph: 'view', title: 'No listings yet', text: 'Files members offer for sale appear here.')
        : const EmptyNote(glyph: 'search', title: 'Nothing matches', text: 'Try other words or another kind.'),
      row: (context, l, reload) => ListingRow(l, names: names, reload: reload));
  }
}

class ListingRow extends StatelessWidget {
  const ListingRow(this.listing, {super.key, required this.names, required this.reload});

  final Listing listing;
  final Names names;
  final Future<void> Function() reload;

  @override
  Widget build(BuildContext context) {
    final l = listing, n = l.claims.length;
    return RowCard(title: l.title, amount: moneyText(l.price, l.currency), text: l.description, tags: [
      StateTag(kindWords[l.kind] ?? 'File'),
      if (!l.listed) const StateTag('Not listed'),
      Text('$n checkable claim${n == 1 ? '' : 's'}${l.fileSize > 0 ? ', ${fileSizeText(l.fileSize)}' : ''}'),
    ], footer: l.mine ? const Text('Your listing') : NameText(names: names, id: l.sellerId, before: 'From '),
      onTap: () async {
        await openScreen(context, ListingScreen(listingId: l.id));
        await reload();
      });
  }
}

class PurchaseRow extends StatelessWidget {
  const PurchaseRow(this.purchase, {super.key, required this.names, required this.reload});

  final Purchase purchase;
  final Names names;
  final Future<void> Function() reload;

  @override
  Widget build(BuildContext context) {
    final p = purchase;
    return RowCard(title: p.title, amount: moneyText(p.price, p.currency), tags: [
      if (purchaseYourTurn(p)) const StateTag('Your turn', accent: true), StateTag(purchaseStatus(p)),
    ], footer: NameText(names: names, id: p.otherId, before: p.buying ? 'From ' : 'To '), onTap: () async {
      await openScreen(context, PurchaseScreen(purchaseId: p.id));
      await reload();
    });
  }
}

/// What waits for the member first, otherwise as the server ordered it.
List<Purchase> _turnFirst(List<Purchase> all) => [
  for (final p in all) if (purchaseYourTurn(p)) p, for (final p in all) if (!purchaseYourTurn(p)) p];

class _Buying extends StatelessWidget {
  const _Buying();

  @override
  Widget build(BuildContext context) {
    final api = _api(context);
    final names = Names(AgoraScope.of(context));
    return PagedList<Purchase>(load: (cursor) => api.purchases(role: 'buyer', cursor: cursor), order: _turnFirst,
      header: const [HelpText('The seller is paid only if every claim of the listing passes a machine check. Otherwise you '
        'get your money back.', padding: EdgeInsets.all(16))],
      empty: const EmptyNote(glyph: 'deposit', title: 'You have not bought anything'),
      row: (_, p, reload) => PurchaseRow(p, names: names, reload: reload));
  }
}

class _Selling extends StatefulWidget {
  const _Selling();

  @override
  State<_Selling> createState() => _SellingState();
}

class _SellingState extends State<_Selling> {
  bool _listings = false;

  @override
  Widget build(BuildContext context) {
    final api = _api(context);
    final names = Names(AgoraScope.of(context));
    final header = [
      Padding(padding: const EdgeInsets.fromLTRB(16, 12, 16, 0), child: Wrap(spacing: 8, children: [
        for (final v in const [false, true]) ChoiceChip(label: Text(v ? 'My listings' : 'Sales'), selected: _listings == v,
          onSelected: (_) => setState(() => _listings = v))])),
      const MoneySection(children: [OnTheWebsite('Listing a file and handing over a sold one are done on the Agora '
        'website: the file is encrypted there before it is sent.')]),
    ];
    return _listings
      ? PagedList<Listing>(key: const ValueKey('listings'), header: header,
          load: (cursor) => api.listings(mine: true, cursor: cursor),
          empty: const EmptyNote(glyph: 'market', title: 'You have not listed a file'),
          row: (_, l, reload) => ListingRow(l, names: names, reload: reload))
      : PagedList<Purchase>(key: const ValueKey('sales'), header: header, order: _turnFirst,
          load: (cursor) => api.purchases(role: 'seller', cursor: cursor),
          empty: const EmptyNote(glyph: 'wait', title: 'No sales yet'),
          row: (_, p, reload) => PurchaseRow(p, names: names, reload: reload));
  }
}
