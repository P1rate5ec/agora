import 'package:material_ui/material_ui.dart';

import 'deal_dispute.dart';
import 'deal_part.dart';
import 'deal_words.dart';
import 'kit.dart';
import 'member_picker.dart';
import 'money_text.dart';

/// The arbiter: named by either side, or drawn by Agora (three names, each side strikes one). They can only divide the
/// deal's money between its two sides.
class ArbiterPart extends StatelessWidget {
  const ArbiterPart(this.part, {super.key, required this.gone});

  final DealPart part;

  /// The arbiter stepped down and no longer sees the deal.
  final VoidCallback gone;

  Future<void> _name(BuildContext context) async {
    final deal = part.deal;
    final who = await pickMember(context, title: 'Choose an arbiter', help: 'Someone with no tie to either side: not a '
      'connection, not in a shared group. They have to accept.',
      exclude: {deal.buyerId, deal.sellerId, deal.arbiterId}.nonNulls.toSet());
    if (who == null || !context.mounted) return;
    await part.ask(context, title: 'Name ${who.name} as arbiter?', yes: 'Name them', done: 'They were asked.',
      body: (_, _) => [const Text('They can read this deal from now on and are asked to accept.'),
        if (deal.state != 'draft') const Quiet('The arbiter is part of the terms, so both sides sign again.')],
      run: () => part.api.nameArbiter(deal.id, who.id));
  }

  @override
  Widget build(BuildContext context) {
    final deal = part.deal;
    final declined = deal.arbiterStatus == 'declined';
    final has = deal.arbiterStatus != null && !declined;
    final pre = beforePayment.contains(deal.state) && !deal.keysFixed;
    final draw = pre && !has ? deal.draw : null;
    final accepted = deal.arbiterStatus == 'accepted';
    final mayStepDown = deal.role == 'arbiter' && accepted && (beforePayment.contains(deal.state)
      || (!deal.bitcoin && const ['funded', 'in_progress', 'disputed'].contains(deal.state)));
    return MoneySection(title: 'Arbiter', glyph: 'decide', children: [
      if (has) Text('${deal.role == 'arbiter' ? 'You' : deal.nameOf(deal.arbiterId)}'
        '${accepted ? ', accepted' : ', asked and not answered yet'}')
      else Text('${declined ? 'The named arbiter will not act. ' : ''}${!pre ? 'Nobody was named for this deal.'
        : deal.bitcoin ? 'Nobody yet. A Bitcoin deal needs an arbiter: theirs is the third key.'
        : 'Nobody yet. Without one, the group mediators or Agora staff decide a dispute.'}'),
      if (has) const Quiet('The arbiter decides only in a dispute, and can only divide the money between the buyer and the '
        'seller.'),
      if (draw != null && !draw.done && deal.party) ...[
        Text(draw.youStruck != null ? 'You struck one name. When the other side has struck one too, the last one is asked.'
          : 'Drawn at random from members with fitting expertise and no tie found. Each side strikes one name; the one '
            'left is asked.'),
        for (final c in draw.candidates) Wrap(crossAxisAlignment: WrapCrossAlignment.center, spacing: 8, children: [
          Text('${deal.nameOf(c)}${draw.available.contains(c) ? '' : draw.youStruck == c ? ' (you struck)'
            : ' (struck by the other side)'}'),
          if (draw.youStruck == null && draw.available.contains(c)) TextButton(onPressed: () => part.ask(context,
            title: 'Strike ${deal.nameOf(c)}?', yes: 'Strike', done: 'Struck.', body: (_, _) => const [
              Text('They will not be the arbiter of this deal. You can strike only one name.')],
            run: () => part.api.strikeArbiter(deal.id, c)),
            child: Text('Strike', semanticsLabel: 'Strike ${deal.nameOf(c)}')),
        ]),
      ],
      if (pre && deal.party) Buttons([
        OutlinedButton(onPressed: () => _name(context),
          child: Text(has ? 'Choose someone else' : 'Name an arbiter')),
        if (!has && draw == null) part.button('Let Agora draw three', () => part.api.drawArbiters(deal.id),
          done: 'Three names were drawn.'),
      ]),
      if (mayStepDown) Buttons([OutlinedButton(child: const Text('Step down'), onPressed: () async {
        final ok = await part.ask(context, title: 'Step down as arbiter?', yes: 'Step down', danger: true,
          thenReload: false, done: 'You stepped down.', body: (_, _) => [Text(deal.state == 'disputed'
            ? 'The dispute then goes to Agora staff. You will not see this deal any more.'
            : 'Both sides are told and can name someone else. You will not see this deal any more.')],
          run: () => part.api.answerArbiter(deal.id, accept: false));
        if (ok) gone();
      })]),
    ]);
  }
}

/// The person named: accept or decline.
class ArbiterAnswer extends StatelessWidget {
  const ArbiterAnswer(this.part, {super.key, required this.gone});

  final DealPart part;
  final VoidCallback gone;

  @override
  Widget build(BuildContext context) {
    final deal = part.deal;
    return MoneySection(title: 'You were named arbiter', glyph: 'decide', accent: true, children: [
      const Text('If the two sides end up in a dispute, you read both and decide once: pay the seller, refund the buyer, or '
        'divide. The money can go nowhere else. You are not paid through this deal.'),
      const Text('You have a few days to decide, and the case stands still until then. You must have no tie to either side. '
        'If you know one of them, decline.'),
      if (deal.bitcoin) const OnTheWebsite('This is a Bitcoin deal: accepting needs the public key of your own wallet, so '
        'it is done on the Agora website.'),
      Buttons([
        if (!deal.bitcoin) part.button('Accept the arbiter role', () => part.api.answerArbiter(deal.id, accept: true),
          primary: true, done: 'You are the arbiter.'),
        OutlinedButton(child: const Text('Decline'), onPressed: () async {
          final ok = await part.ask(context, title: 'Decline the role?', yes: 'Decline', done: 'Declined.',
            thenReload: false, body: (_, _) => const [Text('Both sides are told, without a reason, and name someone else. '
              'You will not see this deal any more.')], run: () => part.api.answerArbiter(deal.id, accept: false));
          if (ok) gone();
        }),
      ]),
    ]);
  }
}

/// The arbiter's decision on a dispute. Final.
class ArbiterDecision extends StatefulWidget {
  const ArbiterDecision(this.part, {super.key});

  final DealPart part;

  @override
  State<ArbiterDecision> createState() => _ArbiterDecisionState();
}

class _ArbiterDecisionState extends State<ArbiterDecision> {
  String? _how;
  int? _share = 5000;

  @override
  Widget build(BuildContext context) {
    final part = widget.part, deal = part.deal;
    final by = deal.dispute?.decideBy;
    final bps = switch (_how) { 'buyer' => 10000, 'seller' => 0, 'split' => _share, _ => null };
    final outcome = switch (_how) { 'buyer' => 'refund_buyer', 'seller' => 'pay_seller', _ => 'split' };
    return MoneySection(title: 'Your decision', glyph: 'decide', accent: true,
      lead: 'Compare the delivery with the written terms, nothing else.'
        '${by == null ? '' : ' Decide by ${timeWords(by)}; after that Agora staff can decide.'}', children: [
        const Text('Where does the open money go?'),
        DivideChoice(value: _how ?? '', labels: const {'seller': 'Seller', 'buyer': 'Buyer', 'split': 'Divide'},
          onChanged: (v) => setState(() { _how = v; _share = 5000; })),
        if (_how == 'split') ShareField(onChanged: (v) => setState(() => _share = v)),
        SplitSums(deal, bps),
        Buttons([FilledButton(
          onPressed: bps == null ? null : () => part.ask(context, title: 'Decide this dispute?', yes: 'Decide for good',
            danger: true, done: 'Decided.', body: (_, _) => [SplitSums(deal, bps),
              Text('This is final. ${deal.bitcoin ? 'The payment is then prepared for signing.'
                : 'The payment partner is told to pay at once.'}')],
            run: () => part.api.decide(deal.id, outcome, buyerBps: outcome == 'split' ? bps : null)),
          child: const Text('Decide'))]),
      ]);
  }
}
