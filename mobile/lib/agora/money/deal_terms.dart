import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import 'deal_part.dart';
import 'deal_words.dart';
import 'deals_api.dart';
import 'kit.dart';
import 'money_text.dart';

/// The agreed terms, what changed since the last version, and signing exactly what is on the screen.
class TermsPart extends StatelessWidget {
  const TermsPart(this.part, {super.key});

  final DealPart part;

  @override
  Widget build(BuildContext context) {
    final deal = part.deal, c = deal.card;
    final pre = beforePayment.contains(deal.state);
    final iSigned = deal.role == 'buyer' ? deal.buyerSigned : deal.sellerSigned;
    final fee = deal.steps.fold(0, (s, m) => s + feeOf(m.amount, deal.feeBps));
    String signed(bool yes) => !pre ? '' : yes ? ' (signed)' : deal.state == 'draft' ? '' : ' (not signed yet)';
    final deliverable = str(c['deliverable']);
    final licence = str(obj(c['licence'])['terms']);
    final by = date(c['delivery_deadline']);
    final grace = integer(c['grace_hours']), review = integer(c['review_window_hours']);
    final change = deal.lastChange;
    return MoneySection(title: 'Terms', glyph: 'promise', children: [
      if (pre && change != null) _Changes(change, deal),
      Fact('Buyer', '${deal.buyerName}${deal.role == 'buyer' ? ', your side' : ''}${signed(deal.buyerSigned)}'),
      Fact('Seller', '${deal.sellerName}${deal.role == 'seller' ? ', you' : ''}${signed(deal.sellerSigned)}'),
      Fact('What is delivered', deliverable.isNotEmpty ? deliverable
        : deal.description.isNotEmpty ? deal.description : 'Not described'),
      if (deliverable.isNotEmpty && deal.description.isNotEmpty) Fact('More', deal.description),
      Fact('Price', moneyText(deal.total, deal.currency)),
      Fact("Agora's fee", '${percentText(deal.feeBps)} on what the seller is paid, at most '
        '${moneyText(fee, deal.currency)}. ${feeHow(deal)}'),
      if (pre && deal.role == 'seller') _OpenFees(part.api),
      Fact('Payment', railWords(deal)),
      Fact('Deliver by', by == null ? 'No date agreed' : '${timeWords(by)}${grace > 0 ? ', plus $grace hours' : ''}. '
        'After that, what is missing goes back to the buyer.'),
      Fact('Review time', review > 0 ? '$review hours after each delivery. If the buyer says nothing, the seller is paid.'
        : 'As set by Agora'),
      Fact('Licence', licence.isEmpty ? 'Nothing agreed about who may use the result' : licence),
      if (deal.works.isNotEmpty) _Works(part, (names) => Fact('Ownership', ownershipWords(deal, names))),
      if (strList(c['expertise']) case final List<String> x when x.isNotEmpty) Fact('Arbiter needs', x.join(', ')),
      if (deal.draftedByAgent case final String a) Quiet('Drafted by the AI agent ${deal.nameOf(a)}. Only people can '
        'sign.'),
      if (deal.state == 'proposed' && deal.party && !iSigned) Buttons([
        FilledButton(onPressed: () => _sign(context), child: const Text('Sign the terms'))]),
      if (pre && deal.party) deal.keysFixed
        ? const Quiet('The deposit address was already given out, so the terms are fixed. To change something, cancel this '
            'deal and make a new one.')
        : OnTheWebsite(deal.state == 'draft' ? 'To edit the terms, open this deal on the Agora website.'
            : 'To suggest a change to the terms, open this deal on the Agora website.'),
    ]);
  }

  Future<void> _sign(BuildContext context) {
    final deal = part.deal, buyer = deal.role == 'buyer';
    var read = false;
    // Only the version on this screen; the server refuses when the other side has changed it meanwhile.
    final digest = deal.digest;
    return part.ask(context, title: 'Sign these terms?', yes: 'Sign', done: 'Signed.', ready: () => read,
      body: (_, set) => [
        Text(buyer ? '${deal.buyerGroupId == null ? 'You' : 'Your group'} will pay '
            '${moneyText(deal.total, deal.currency)} for "${deal.title}", delivered by ${deal.sellerName}.'
          : 'You will deliver "${deal.title}" to ${deal.buyerName} for ${moneyText(deal.total, deal.currency)}.'),
        if (deal.transferBps != null) _Works(part, (names) => Text('Ownership: ${ownershipWords(deal, names)}',
          style: const TextStyle(fontWeight: FontWeight.w700))),
        Quiet('Your signature counts for the version on this page. If anything is changed later, it falls away and you '
          'are asked again.${buyer ? ' Nothing is charged by signing.' : ''}'),
        CheckboxListTile(contentPadding: EdgeInsets.zero, controlAffinity: ListTileControlAffinity.leading, value: read,
          title: const Text('I have read every term on this page'), onChanged: (v) => set(() => read = v ?? false)),
      ], run: () => part.api.sign(deal.id, digest));
  }
}

class _Changes extends StatelessWidget {
  const _Changes(this.change, this.deal);

  final Json change;
  final Deal deal;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    Text('${capital(roleWords(strOrNull(change['by_role']), mine: deal.role))} changed the terms on '
      '${timeWords(date(change['at']))}. Both have to sign the new version.',
      style: const TextStyle(fontWeight: FontWeight.w700)),
    for (final c in objList(change['changes'])) Padding(padding: const EdgeInsets.only(top: 8),
      child: MergeSemantics(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(changedField(str(c['field']))),
        Quiet('Before: ${changedValue(str(c['field']), c['before'], deal.currency)}'),
        Text('Now: ${changedValue(str(c['field']), c['after'], deal.currency)}'),
      ]))),
  ]);
}

/// [builder] with the names of the works the terms are about; "a registered work" for one that cannot be read.
class _Works extends StatefulWidget {
  const _Works(this.part, this.builder);

  final DealPart part;
  final Widget Function(List<String> names) builder;

  @override
  State<_Works> createState() => _WorksState();
}

class _WorksState extends State<_Works> {
  late final Future<List<String?>> _names = Future.wait([for (final id in widget.part.deal.works) widget.part.api.workName(id)]);

  @override
  Widget build(BuildContext context) => FutureBuilder<List<String?>>(future: _names, builder: (context, snap) =>
    widget.builder([for (final (i, _) in widget.part.deal.works.indexed) snap.data?[i] ?? 'a registered work']));
}

/// Before a seller signs: what they still owe Agora from earlier sales. Nothing when there is nothing.
class _OpenFees extends StatefulWidget {
  const _OpenFees(this.api);

  final DealsApi api;

  @override
  State<_OpenFees> createState() => _OpenFeesState();
}

class _OpenFeesState extends State<_OpenFees> {
  late final Future<List<FeeLine>> _lines = widget.api.fees().catchError((Object _) => <FeeLine>[]);

  @override
  Widget build(BuildContext context) => FutureBuilder<List<FeeLine>>(future: _lines, builder: (context, snap) {
    final open = openFees(snap.data ?? const []);
    return open.isEmpty ? const SizedBox.shrink() : Fact('Your fees to Agora, still open', open);
  });
}
