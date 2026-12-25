import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import 'deal_part.dart';
import 'deal_words.dart';
import 'deals_api.dart';
import 'kit.dart';
import 'money_text.dart';
import 'prints.dart';

/// When it goes wrong: a dispute with evidence, or ending the deal together with an offer.

/// "Share that goes back to the buyer (%)"; null while it is not a share.
class ShareField extends StatefulWidget {
  const ShareField({super.key, required this.onChanged});

  final ValueChanged<int?> onChanged;

  @override
  State<ShareField> createState() => _ShareFieldState();
}

class _ShareFieldState extends State<ShareField> {
  bool _bad = false;

  @override
  Widget build(BuildContext context) => TextFormField(initialValue: '50',
    keyboardType: const TextInputType.numberWithOptions(decimal: true),
    decoration: InputDecoration(labelText: 'Back to the buyer, in %', errorMaxLines: 3,
      errorText: _bad ? 'Enter a number from 0 to 100, with at most two decimals.' : null),
    onChanged: (t) {
      setState(() => _bad = bpsOf(t) == null);
      widget.onChanged(bpsOf(t));
    });
}

/// The exact amounts of a division, before anybody agrees to it.
class SplitSums extends StatelessWidget {
  const SplitSums(this.deal, this.buyerBps, {super.key});

  final Deal deal;
  final int? buyerBps;

  @override
  Widget build(BuildContext context) {
    final bps = buyerBps;
    if (bps == null) return const SizedBox.shrink();
    final s = splitOf(deal, bps);
    final billed = feeBilled(deal);
    return Semantics(liveRegion: true, container: true, child: Column(children: [
      AmountLine('Back to the buyer', moneyText(s.buyer, deal.currency), strong: true),
      AmountLine('To the seller', moneyText(billed ? s.seller + s.fee : s.seller, deal.currency), strong: true),
      AmountLine("Agora's fee${billed ? ', billed to the seller separately' : ", on the seller's part"}",
        moneyText(s.fee, deal.currency)),
      if (deal.bitcoin) const Quiet('The network fee comes off these amounts.'),
    ]));
  }
}

/// All to one side, or divided: the three choices of an offer and of a decision.
class DivideChoice extends StatelessWidget {
  const DivideChoice({super.key, required this.value, required this.labels, required this.onChanged});

  /// 'buyer', 'seller' or 'split'.
  final String value;
  final Map<String, String> labels;
  final ValueChanged<String> onChanged;

  @override
  Widget build(BuildContext context) => Wrap(spacing: 8, runSpacing: 4, children: [
    for (final e in labels.entries) ChoiceChip(label: Text(e.value), selected: value == e.key,
      onSelected: (_) => onChanged(e.key)),
  ]);
}

class CaseNoteView extends StatelessWidget {
  const CaseNoteView(this.note, {super.key});

  final CaseNote note;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    Quiet('${capital(roleWords(note.role, mine: note.yours ? note.role : null))}, ${timeWords(note.at)}'),
    QuoteText(note.text),
    PrintsOnRecord(note.files),
  ]);
}

/// The case, for the people in it.
class DisputePart extends StatelessWidget {
  const DisputePart(this.part, {super.key});

  final DealPart part;

  @override
  Widget build(BuildContext context) {
    final deal = part.deal, x = deal.dispute!;
    final open = x.open && deal.state == 'disputed';
    final res = x.resolution;
    return MoneySection(title: open ? 'Dispute' : 'Dispute (ended)', glyph: 'dispute', children: [
      Text([
        '${capital(x.openedBy == null ? 'it was opened' : '${roleWords(x.openedBy, mine: deal.role)} opened it')}'
          '${x.openedAt == null ? '' : ' on ${timeWords(x.openedAt)}'}.',
        if (open) switch (x.decider) {
          'arbiter' => 'The arbiter decides${x.decideBy == null ? '.'
            : ', until ${timeWords(x.decideBy)}; after that Agora staff can decide.'}',
          'governance' => 'The mediators of the group decide.',
          _ => 'Agora staff, or a mediator they name, decide.${x.mediatorNamed ? ' A mediator was named.' : ''}' },
      ].join(' ')),
      if (res != null) Text('${res['by'] == 'parties' ? 'Both sides agreed' : 'Decided'}: '
        '${percentText(integer(res['buyer_bps']))} of the open money back to the buyer, '
        '${percentText(integer(res['seller_bps']))} to the seller.'),
      for (final n in x.notes) CaseNoteView(n),
      if (open && deal.party) Buttons([
        OutlinedButton(onPressed: () => _add(context), child: const Text('Add to the case')),
        if (x.canWithdraw) TextButton(onPressed: () => part.ask(context, title: 'Take the dispute back?',
          yes: 'Take it back', done: 'The dispute is closed.', body: (_, _) => const [
            Text('The deal goes on where it stopped. The time limits start again from now, so nobody loses the time the '
              'dispute took.')],
          run: () => part.api.withdrawDispute(deal.id)), child: const Text('Take the dispute back')),
      ]),
      if (open) const Quiet('Whoever decides reads everything written here. Your private messages are not part of it.'),
    ]);
  }

  Future<void> _add(BuildContext context) {
    var text = '';
    var files = <FilePrint>[];
    return part.ask(context, title: 'Add to the case', yes: 'Add', done: 'Added.',
      ready: () => text.trim().isNotEmpty, body: (_, set) => [
        WordsField(label: 'What should be known', max: 5000, lines: 4, onChanged: (v) => set(() => text = v),
          help: 'Both sides and whoever decides read it. It cannot be changed later.'),
        FilePrints(label: 'Evidence files (optional)', value: files, onChanged: (v) => set(() => files = v)),
      ], run: () => part.api.addToCase(part.deal.id, text.trim(), [for (final f in files) f.hash]));
  }
}

/// One side offered how to end the deal; the other answers.
class OfferPart extends StatelessWidget {
  const OfferPart(this.part, {super.key});

  final DealPart part;

  @override
  Widget build(BuildContext context) {
    final deal = part.deal, o = deal.offer!;
    final mine = o.byRole == deal.role;
    return MoneySection(title: mine ? 'Your offer' : 'An offer to end this deal', glyph: 'bond', accent: !mine,
      lead: '${mine ? 'You' : capital(roleWords(o.byRole))} offered this on ${timeWords(o.at)} for the '
        '${moneyText(o.open, deal.currency)} that is still open.', children: [
        SplitSums(deal, o.buyerBps),
        if (o.note.isNotEmpty) QuoteText(o.note),
        Buttons([
          if (!mine) FilledButton(child: const Text('Accept the offer'), onPressed: () => part.ask(context,
            title: 'Accept this offer?', yes: 'Accept', done: 'Agreed.', body: (_, _) => [SplitSums(deal, o.buyerBps),
              Text('The open steps end this way${deal.state == 'disputed' ? ', and the dispute is over' : ''}. '
                'This is final.')],
            run: () => part.api.acceptOffer(deal.id, o.id))),
          part.button(mine ? 'Take the offer back' : 'Decline', () => part.api.withdrawOffer(deal.id),
            done: mine ? 'Your offer is withdrawn.' : 'Declined.'),
        ]),
      ]);
  }
}

/// Ways out of a paid deal.
class EndPart extends StatelessWidget {
  const EndPart(this.part, {super.key});

  final DealPart part;

  @override
  Widget build(BuildContext context) {
    final deal = part.deal;
    final mayOffer = !deal.contested && deal.offer == null && deal.open > 0;
    final mayDispute = !deal.contested && const ['funded', 'in_progress'].contains(deal.state);
    if (!mayOffer && !mayDispute) return const SizedBox.shrink();
    return MoneySection(title: 'Ending this deal', glyph: 'judge', children: [Buttons([
      if (mayOffer) OutlinedButton(onPressed: () => _offer(context), child: const Text('Offer to end the deal')),
      if (mayDispute) OutlinedButton(onPressed: () => _dispute(context), child: const Text('Open a dispute')),
    ])]);
  }

  Future<void> _offer(BuildContext context) {
    final deal = part.deal;
    var how = 'buyer', note = '';
    int? share = 5000;
    int? bps() => how == 'buyer' ? 10000 : how == 'seller' ? 0 : share;
    return part.ask(context, title: 'How should the open money be divided?', yes: 'Send the offer',
      done: 'The offer was sent.', ready: () => bps() != null, body: (_, set) => [
        Text('Still open: ${moneyText(deal.open, deal.currency)}. What was already paid stays as it is. Nothing happens '
          'until the other side accepts.'),
        DivideChoice(value: how, labels: const {'buyer': 'All back', 'seller': 'All paid', 'split': 'Divide'},
          onChanged: (v) => set(() { how = v; share = 5000; })),
        if (how == 'split') ShareField(onChanged: (v) => set(() => share = v)),
        SplitSums(deal, bps()),
        WordsField(label: 'A word to the other side (optional)', max: 1000, lines: 2, onChanged: (v) => note = v),
      ], run: () => part.api.offer(deal.id, bps()!, note.trim()));
  }

  Future<void> _dispute(BuildContext context) {
    final deal = part.deal;
    var text = '';
    var files = <FilePrint>[];
    final who = deal.arbiterStatus == 'accepted' ? 'the arbiter' : 'the group mediators or Agora staff';
    return part.ask(context, title: 'Open a dispute?', yes: 'Open the dispute', danger: true,
      done: 'The dispute is open.', ready: () => text.trim().isNotEmpty, body: (_, set) => [
        Text('Nothing is paid or refunded from now on, until $who decided or you both agree. The open part is '
          '${moneyText(deal.open, deal.currency)}.'),
        WordsField(label: 'What went wrong', max: 5000, lines: 4, onChanged: (v) => set(() => text = v),
          help: 'Name the term that was not kept, and what you received instead.'),
        FilePrints(label: 'Evidence files (optional)', value: files, onChanged: (v) => set(() => files = v)),
        const Quiet('Often a message, or "Ask for changes", is faster.'),
      ], run: () => part.api.openDispute(deal.id, text.trim(), [for (final f in files) f.hash]));
  }
}
