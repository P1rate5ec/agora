import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import '../features/launch_features.dart';
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'kit.dart';
import 'lookthenpay_api.dart';
import 'lookthenpay_screen.dart' show PurchaseRow;
import 'lookthenpay_words.dart';
import 'money_text.dart';
import 'paged_list.dart';
import 'purchase_screen.dart';

/// Claims as sentences, with the result where there is one.
class ClaimList extends StatelessWidget {
  const ClaimList(this.claims, {super.key, this.results = const {}});

  final List<Claim> claims;
  final Map<String, bool> results;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      for (final c in claims) MergeSemantics(child: Padding(padding: const EdgeInsets.symmetric(vertical: 4),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Padding(padding: const EdgeInsetsDirectional.only(end: 10, top: 1), child: ExcludeSemantics(child: Icon(
            switch (results[c.id]) { true => Icons.check_circle_outline, false => Icons.cancel_outlined,
              null => Icons.rule_rounded },
            size: 18, color: results[c.id] == false ? scheme.error : scheme.primary))),
          Expanded(child: Text('${c.text}${switch (results[c.id]) {
            true => ': passed', false => ': did not pass', null => '' }}',
            style: results[c.id] == false ? TextStyle(color: scheme.error) : null)),
        ]))),
    ]);
  }
}

/// One file for sale: what it is, what is checked, and for its seller the ways to manage it.
class ListingScreen extends StatelessWidget {
  const ListingScreen({super.key, required this.listingId});

  final String listingId;

  @override
  Widget build(BuildContext context) =>
    FeatureGate(feature: Feature.lookThenPay, title: 'Look Then Pay', child: _ListingPage(listingId));
}

typedef _Data = ({Listing listing, List<Purchase> sales});

class _ListingPage extends StatelessWidget {
  const _ListingPage(this.id);

  final String id;

  Future<_Data> _load(LookThenPayApi api) async {
    final l = await api.listing(id);
    if (!l.mine) return (listing: l, sales: const <Purchase>[]);
    return (listing: l, sales: (await api.purchases(role: 'seller', listingId: id)).$1);
  }

  @override
  Widget build(BuildContext context) {
    final s = AgoraScope.of(context);
    final api = LookThenPayApi(s.agora.http);
    final names = Names(s);
    return Scaffold(appBar: AppBar(title: const Text('Listing')), body: PageLoader<_Data>(load: () => _load(api),
      builder: (context, data, reload) {
        final l = data.listing;
        final price = moneyText(l.price, l.currency);
        final format = str(l.about['format']);
        return [
          MoneySection(children: [
            Semantics(header: true, child: Text(l.title, style: Theme.of(context).textTheme.titleLarge)),
            Text(price, style: Theme.of(context).textTheme.titleMedium),
            Wrap(spacing: 6, runSpacing: 6, children: [StateTag(kindWords[l.kind] ?? 'File'),
              if (!l.listed) const StateTag('Not listed')]),
            Text(l.description.isEmpty ? 'The seller has not written a description.' : l.description),
          ]),
          if (l.mine) _Owner(l, api: api, reload: reload)
          else if (l.myPurchaseId case final String p) NextCard(mine: true, title: 'You have started to buy this',
            text: 'Open your purchase to see where it stands.', children: [Buttons([FilledButton(
              onPressed: () async {
                await openScreen(context, PurchaseScreen(purchaseId: p));
                await reload();
              }, child: const Text('Open my purchase'))])])
          else const MoneySection(title: 'How buying works', children: [
            Timeline([
              ('You ask for the file', '', PathState.ahead), ('The seller hands it over, locked', '', PathState.ahead),
              ('You pay by card', '', PathState.ahead), ('The claims are checked', '', PathState.ahead),
              ('You get the file and the seller is paid, or you get your money back', '', PathState.ahead)]),
            OnTheWebsite('Buying is done on the Agora website. A purchase you start there shows up here, and you can check '
              'the claims and save the file on this phone.'),
          ]),
          MoneySection(title: 'What is checked before the seller is paid', glyph: 'verify', children: [
            ClaimList(l.claims),
            const Quiet('A fixed script opens the file in a sealed room and answers only pass or fail for each claim. It '
              'does not judge whether the seller has the rights to the file, or anything these claims do not say.'),
          ]),
          MoneySection(title: 'Details', children: [
            if (!l.mine) NameText(names: names, id: l.sellerId, before: 'Seller: ', link: true),
            Fact('File', [l.fileName, if (format.isNotEmpty) formatWords[format] ?? format,
              if (l.fileSize > 0) fileSizeText(l.fileSize)].where((x) => x.isNotEmpty).join(' · ')),
            Fact('What a buyer may do with it', l.licence.isEmpty
              ? 'The seller has not said. Ask before you buy.' : l.licence),
            if (l.createdAt != null) Fact('Listed', dateWords(l.createdAt)),
            if (!l.mine) Buttons([TextButton(child: const Text('Report this listing'),
              onPressed: () => reportWith(context, (r, d) => api.report(l.id, r, d)))]),
          ]),
          if (l.mine) ...[
            const SectionTitle('Sales of this file'),
            if (data.sales.isEmpty) const HelpText('Nobody has asked for it yet.'),
            for (final p in data.sales) PurchaseRow(p, names: names, reload: reload),
          ],
        ];
      }));
  }
}

class _Owner extends StatelessWidget {
  const _Owner(this.l, {required this.api, required this.reload});

  final Listing l;
  final LookThenPayApi api;
  final Future<void> Function() reload;

  Future<void> _edit(BuildContext context) async {
    var title = l.title, words = l.description, licence = l.licence;
    int? price = l.price;
    final ok = await askFirst(context, title: 'Edit this listing', yes: 'Save',
      ready: () => title.trim().length >= 3 && (price ?? 0) > 0, body: (_, set) => [
        WordsField(label: 'Title', lines: 1, max: 200, initial: title, onChanged: (v) => set(() => title = v)),
        WordsField(label: 'Description', lines: 4, max: 5000, initial: words, onChanged: (v) => words = v),
        WordsField(label: 'What a buyer may do with the file', lines: 1, max: 200, initial: licence,
          onChanged: (v) => licence = v),
        TextFormField(initialValue: amountInput(l.price, l.currency),
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          onChanged: (v) => set(() => price = parseAmount(v, l.currency)),
          decoration: InputDecoration(labelText: 'Price in ${l.currency}', errorMaxLines: 2,
            errorText: (price ?? 0) > 0 ? null : 'Enter a price, for example 25.00.')),
        const Quiet('Sales already started keep the version they began with. The file and its claims are changed on the '
          'Agora website.'),
      ], run: () => api.edit(l, title: title.trim(), description: words.trim(), licence: licence.trim(), price: price!));
    if (ok && context.mounted) showAgoraSnack(context, 'Saved.');
    if (ok) await reload();
  }

  @override
  Widget build(BuildContext context) => MoneySection(title: 'Your listing', glyph: 'market',
    lead: l.listed ? 'Members can find and buy this file.' : 'Only you can see this. Sales already started go on.',
    children: [Buttons([
      OutlinedButton(onPressed: () => _edit(context), child: const Text('Edit')),
      if (l.listed) OutlinedButton(child: const Text('Take off the market'), onPressed: () async {
        final ok = await askFirst(context, title: 'Take this off the market?', yes: 'Take it off', body: (_, _) => const [
          Text('Buyers who are still waiting for the file are told that it is cancelled. Sales where the file is handed '
            'over go on.')], run: () => api.withdraw(l.id));
        if (ok) await reload();
      }) else RunButton(label: 'List it again', run: () async {
        await api.relist(l.id);
        await reload();
      }),
      TextButton(child: const Text('Delete'), onPressed: () async {
        final ok = await askFirst(context, title: 'Delete this listing for good?', yes: 'Delete', danger: true,
          body: (_, _) => const [Text('This cannot be undone.')], run: () => api.remove(l.id));
        if (ok && context.mounted) await Navigator.maybePop(context);
      }),
    ])]);
}
