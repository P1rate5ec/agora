import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import '../widgets/parts.dart';
import 'deal_part.dart';
import 'deal_words.dart';
import 'deals_api.dart';
import 'kit.dart';
import 'money_text.dart';
import 'prints.dart';

/// The steps of a deal: deliver, look, approve, send back with what is missing, and where each step's money is.
class StepsPart extends StatelessWidget {
  const StepsPart(this.part, {super.key, required this.maxRounds});

  final DealPart part;
  final int maxRounds;

  @override
  Widget build(BuildContext context) {
    final steps = part.deal.steps;
    return MoneySection(title: steps.length == 1 ? 'Delivery' : 'Steps (${steps.length})', glyph: 'tasks', children: [
      for (final m in steps) ...[
        if (m != steps.first) const Divider(),
        _Step(part, m, maxRounds),
      ]]);
  }
}

class _Step extends StatelessWidget {
  const _Step(this.part, this.step, this.maxRounds);

  final DealPart part;
  final DealStep step;
  final int maxRounds;

  Deal get deal => part.deal;
  String get _name => 'step ${step.position + 1}';
  String get _what => step.description.isEmpty ? deal.title : step.description;

  @override
  Widget build(BuildContext context) {
    final m = step;
    final buyer = deal.role == 'buyer', seller = deal.role == 'seller';
    final live = deal.state == 'funded' || deal.state == 'in_progress';
    final wrongFile = m.state == 'delivered' && m.checked && !m.checkPassed;
    final due = m.autoRefund ?? m.changesDue;
    final delivered = m.deliveredAt != null && m.state != 'pending';
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      AmountLine('${deal.steps.length > 1 ? '${m.position + 1}. ' : ''}$_what', moneyText(m.amount, deal.currency),
        strong: true),
      Align(alignment: AlignmentDirectional.centerStart, child: StateTag(stepState(m.state))),
      Quiet('Accepted when ${conditionWords(m.condition)}.${m.deadline == null ? '' : ' Date: ${timeWords(m.deadline)}.'}',
        top: 6),
      if (m.agreedFile case final String f) PrintsOnRecord([f]),
      for (final (note, at) in m.changes) Padding(padding: const EdgeInsets.only(top: 8),
        child: QuoteText('Changes asked for on ${timeWords(at)}:\n$note')),
      if (m.state == 'pending' && live && due != null) Padding(padding: const EdgeInsets.only(top: 6),
        child: Text('Goes back to the buyer if it is not delivered by ${timeWords(due)}.')),
      if (delivered) ...[
        Padding(padding: const EdgeInsets.only(top: 6), child: Text('Delivered ${timeWords(m.deliveredAt)}.'
          '${m.state == 'delivered' && live && m.autoRelease != null && !wrongFile && !deal.contested
            ? ' Paid to the seller on ${timeWords(m.autoRelease)} if the buyer says nothing.' : ''}')),
        if (m.note.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 6), child: QuoteText(m.note)),
        PrintsOnRecord(m.files),
        if (m.checked && m.state == 'delivered') m.checkPassed ? const Text('The agreed check passes.')
          : ProblemText('The agreed check does not pass yet: ${m.checkWhy}.'),
      ],
      if (_moneyWords() case final String w) Padding(padding: const EdgeInsets.only(top: 6), child: Text(w)),
      Padding(padding: const EdgeInsets.only(top: 8), child: Buttons([
        if (live && !deal.contested) ...[
          if (seller && (m.state == 'pending' || wrongFile)) FilledButton(onPressed: () => _deliver(context),
            child: Text(m.changes.isEmpty && !wrongFile ? 'Deliver' : 'Deliver again',
              semanticsLabel: 'Deliver $_name')),
          if ((buyer || seller) && m.state == 'delivered' && m.checked && m.checkPassed) FilledButton(
            onPressed: () => part.ask(context, title: 'Pay this step now?', yes: 'Pay out', done: 'Payment ordered.',
              body: (_, _) => [_PayOut(deal, m),
                const Text('The agreed check passed, so no approval is needed. This cannot be taken back.')],
              run: () => part.api.releaseOnCheck(deal.id, m.id)),
            child: Text('Pay out now', semanticsLabel: 'Pay out $_name now')),
          if (buyer && m.state == 'delivered' && !m.checked) FilledButton(onPressed: () => part.ask(context,
            title: 'Accept this delivery?', yes: 'Accept', done: 'Accepted.', body: (_, _) => [
              Text('You accept: $_what'), _PayOut(deal, m),
              Text('${deal.bitcoin ? 'You then sign the payment in your own wallet, on the Agora website.'
                : 'The money the buyer already paid in goes to the seller now.'} This cannot be taken back, so check the '
                'work first.')],
            run: () => part.api.approve(deal.id, m.id)),
            child: Text('Approve', semanticsLabel: 'Approve $_name')),
          if (buyer && m.state == 'delivered' && m.rounds < maxRounds) OutlinedButton(
            onPressed: () => _askForChanges(context),
            child: Text('Ask for changes', semanticsLabel: 'Ask for changes to $_name')),
        ],
        if ((buyer || seller) && m.state == 'payout_failed') FilledButton(onPressed: () => part.ask(context,
          title: 'Send this payment again?', yes: 'Send again', done: 'Sent again.', body: (_, _) => [
            const Text('The payment partner could not complete it, or the bank returned it. It is sent again to the same '
              'place; nobody can change the destination here.'),
            Quiet(seller ? 'Check first, on the Agora website, that your payout account is complete.'
              : 'If it fails again, ask the seller to check their payout account.')],
          run: () => part.api.retryPayout(deal.id, m.id)),
          child: Text('Send the payment again', semanticsLabel: 'Send the payment of $_name again')),
      ])),
      if (buyer && live && m.state == 'delivered' && m.rounds >= maxRounds) Quiet('You asked for changes ${m.rounds} '
        'times, the most a step allows. Approve it, or open a dispute.'),
    ]);
  }

  /// Where the money of a settled or moving step went, in exact amounts.
  String? _moneyWords() {
    final p = step.payout;
    if (p['outcome'] == null || p['gross'] == null) return null;
    String? part(String key, String after) => integer(p[key]) == 0 ? null
      : '${moneyText(integer(p[key]), deal.currency)} $after';
    final parts = [part('buyer_refund', 'back to the buyer'), part('seller_net', 'for the seller'),
      part('fee', 'Agora fee')].nonNulls.join(', ');
    return '${switch (step.state) { 'releasing' => 'On its way', 'payout_failed' => 'Stopped', _ => 'Settled' }}: $parts.'
      '${p['outcome'] == 'chargeback' ? " Returned by the buyer's bank." : ''}';
  }

  Future<void> _deliver(BuildContext context) {
    var note = '';
    var files = <FilePrint>[];
    final want = step.agreedFile;
    final needsFile = step.condition == 'hash_match';
    return part.ask(context, title: 'Deliver: $_what', yes: 'Mark as delivered',
      done: 'Delivered. The buyer was told.',
      ready: () => needsFile ? files.isNotEmpty : note.trim().isNotEmpty || files.isNotEmpty, body: (_, set) => [
        WordsField(label: 'What you delivered', onChanged: (v) => set(() => note = v),
          help: 'Say what it is and where it is. For example: report and notebook, sent in our chat today.'),
        FilePrints(label: needsFile ? 'The agreed file' : 'Files (optional)', value: files,
          onChanged: (v) => set(() => files = v)),
        if (want != null && files.isNotEmpty && !files.any((f) => f.hash == want)) const ProblemText('None of these is '
          'the agreed file. This step is not paid until the agreed file is delivered.'),
        Quiet(needsFile ? 'The agreed file is recognised by its fingerprint; then the step can be paid at once.'
          : 'The buyer then has the review time to approve it, ask for changes or open a dispute.'),
      ], run: () => part.api.deliver(deal.id, step.id, note.trim(), [for (final f in files) f.hash]));
  }

  Future<void> _askForChanges(BuildContext context) {
    var note = '';
    final left = maxRounds - step.rounds;
    return part.ask(context, title: 'What should change?', yes: 'Send back', done: 'Sent back to the seller.',
      ready: () => note.trim().isNotEmpty, body: (_, set) => [
        WordsField(label: 'What is missing or wrong', lines: 4,
          onChanged: (v) => set(() => note = v)),
        Quiet('Compare it with the written terms. The step goes back to the seller, who gets at least one more review time to answer. You can do this $left '
          'more ${left == 1 ? 'time' : 'times'}. Nothing is paid meanwhile.'),
      ], run: () => part.api.askForChanges(deal.id, step.id, note.trim()));
  }
}

/// Who gets how much when a step is paid out.
class _PayOut extends StatelessWidget {
  const _PayOut(this.deal, this.step);

  final Deal deal;
  final DealStep step;

  @override
  Widget build(BuildContext context) {
    final fee = feeOf(step.amount, deal.feeBps);
    final billed = feeBilled(deal);
    return Column(children: [
      AmountLine('To the seller', moneyText(billed ? step.amount : step.amount - fee, deal.currency), strong: true),
      AmountLine("Agora's fee${billed ? ', billed to the seller separately' : ''}", moneyText(fee, deal.currency)),
      if (deal.bitcoin) const Quiet("The network fee is taken from the seller's part."),
    ]);
  }
}
