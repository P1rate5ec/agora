/// Words and sums of the deal screens: states, whose turn it is, and the one sentence that says what happens next. The
/// same as the web's (web/src/components/escrow/words.ts), except that paying, payout accounts and Bitcoin signing point
/// to the Agora website.
library;

import '../api/json_http.dart';
import 'deals_api.dart';
import 'money_text.dart';

const beforePayment = ['draft', 'proposed', 'accepted'];
const paidStates = ['funded', 'in_progress', 'disputed'];
const dealsOver = ['closed', 'cancelled', 'released', 'refunded'];

String dealState(String s) => const {
  'draft': 'Draft', 'proposed': 'Waiting for signatures', 'accepted': 'Signed, not paid yet',
  'funding_held': 'Payment being checked', 'funded': 'Paid, work can start', 'in_progress': 'Work in progress',
  'disputed': 'In dispute', 'settling': 'Money on its way', 'released': 'Paid out', 'refunded': 'Refunded',
  'closed': 'Finished', 'cancelled': 'Cancelled',
}[s] ?? s.replaceAll('_', ' ');

String stepState(String s) => const {
  'pending': 'Not delivered', 'delivered': 'Delivered', 'releasing': 'Money on its way',
  'payout_failed': 'Payment stopped', 'released': 'Paid to the seller', 'refunded': 'Back to the buyer',
  'split': 'Divided',
}[s] ?? s.replaceAll('_', ' ');

String roleWords(String? r, {String? mine}) => r != null && r == mine ? 'you' : switch (r) {
  'buyer' => 'the buyer', 'seller' => 'the seller', 'arbiter' => 'the arbiter', 'staff' => 'Agora staff',
  'agent' => 'the AI agent', _ => 'Agora' };

String conditionWords(String c) => const {
  'both_sign_off': 'the buyer looks and approves', 'hash_match': 'it is exactly one agreed file',
  'deadline': 'it is delivered by a fixed date', 'seal_unsealed': 'a sealed result is opened',
  'referee_check': 'an agreed referee check passes', 'score_threshold': 'a score reaches a number',
}[c] ?? c.replaceAll('_', ' ');

/// How this deal is paid, never called escrow: a card payment is held by the payment partner until the work is accepted.
String railWords(Deal d) => d.buyerGroupId != null ? "From the group's wallet, after a group vote"
  : d.bitcoin ? 'Bitcoin: two of three keys sign every payment' : 'Card: payment on acceptance';

/// How Agora's fee is collected on this deal (web/src/components/escrow/Fees.tsx).
String feeHow(Deal d) {
  if (d.feeMode == 'application') {
    return 'Taken out of the card payment by the payment partner; the fee on anything refunded goes back with it.';
  }
  return d.feeMode == 'taken' || d.bitcoin || d.buyerGroupId != null ? "Taken from the seller's part."
    : 'Billed to the seller separately.';
}

/// True when the seller gets the fee as a bill, so it does not come off a payment.
bool feeBilled(Deal d) => d.feeMode != 'application' && d.feeMode != 'taken' && !d.bitcoin && d.buyerGroupId == null;

const feeStates = {'due': 'Not billed yet', 'invoiced': 'Billed', 'paid': 'Paid', 'waived': 'Not charged',
  'void': 'Nothing owed', 'collected': 'Taken at payment', 'credit': 'To be given back', 'settled': 'Given back'};

/// The seller's unpaid fees, one sum per currency; empty when there are none.
String openFees(List<FeeLine> lines) => [for (final c in {for (final f in lines) if (f.open) f.currency})
  moneyText(lines.where((f) => f.open && f.currency == c).fold(0, (s, f) => s + f.amount), c)].join(' and ');

/// What the signed terms do to the ownership of the named [works].
String ownershipWords(Deal d, List<String> works) {
  final names = works.length < 2 ? works.join() : '${works.sublist(0, works.length - 1).join(', ')} and ${works.last}';
  return switch (d.transferBps) {
    final int bps => '${percentText(bps)} of $names passes from the seller to the buyer after the last payment.',
    null => 'Stays as it is. The deal is about $names.',
  };
}

/// Dividing the open money, step by step like the server: the buyer's part of each step is rounded down.
({int buyer, int seller, int fee}) splitOf(Deal d, int buyerBps) {
  var buyer = 0, seller = 0, fee = 0;
  for (final m in d.steps) {
    if (const ['released', 'refunded', 'split'].contains(m.state)) continue;
    if (!d.bitcoin && const ['releasing', 'payout_failed'].contains(m.state)) continue;
    final back = m.amount * buyerBps ~/ 10000;
    final f = feeOf(m.amount - back, d.feeBps);
    buyer += back;
    fee += f;
    seller += m.amount - back - f;
  }
  return (buyer: buyer, seller: seller, fee: fee);
}

DateTime? _earliest(Iterable<DateTime?> times) {
  final t = times.nonNulls.toList()..sort();
  return t.firstOrNull;
}

typedef Next = ({bool mine, String title, String text});
Next _wait(String title, String text) => (mine: false, title: title, text: text);
Next _turn(String title, String text) => (mine: true, title: title, text: text);

const _signOnWeb = 'It is signed in your own wallet, on the Agora website.';

/// What happens next for the person looking.
Next nextOf(Deal d) {
  final buyer = d.role == 'buyer', seller = d.role == 'seller', arbiter = d.role == 'arbiter';
  final other = buyer ? 'the seller' : 'the buyer';
  final asked = d.arbiterStatus == 'nominated';
  if (arbiter && asked && beforePayment.contains(d.state)) {
    return _turn('Will you be the arbiter?', 'You decide only if both sides end up in a dispute. Accept or decline below.');
  }
  if (d.contested) {
    return _wait("The buyer's bank is reviewing the card payment",
      'No money of this deal moves until the bank has answered. This can take weeks.');
  }
  final offer = d.offer;
  if (offer != null && d.party && offer.byRole != d.role && paidStates.contains(d.state)) {
    return _turn('An offer waits for your answer', '${capital(other)} offered how to divide the open money. Accept it, or '
      'decline and go on as before.');
  }
  switch (d.state) {
    case 'draft':
      const text = 'Check every term, then send it to the other side. Nothing is binding before both have signed.';
      return arbiter ? _wait('This deal is still a draft', text) : _turn('This deal is still a draft', text);
    case 'proposed':
      if (arbiter) {
        return _wait('The two sides are reading the terms', 'They sign when they agree. You have nothing to do.');
      }
      return (buyer ? d.buyerSigned : d.sellerSigned)
        ? _wait('Waiting for $other to sign', 'You signed these terms. If they change anything, your signature falls away '
            'and you see the difference.')
        : _turn('Read the terms and sign', 'Your signature counts for exactly the terms below.');
    case 'accepted':
      if (asked) {
        return _wait('Waiting for the arbiter', 'The named arbiter has to accept the role before money goes in.');
      }
      if (d.bitcoin && d.address == null) {
        return (mine: !arbiter, title: 'The Bitcoin address is not ready', text: 'Buyer, seller and arbiter each add the '
          'public key of their own wallet on the Agora website.');
      }
      if (buyer && d.buyerGroupId != null) {
        return _turn('Your group decides about the payment', 'The vote and the payment are done on the Agora website.');
      }
      if (buyer) {
        return _turn('The next step is the payment', 'It is done on the Agora website. Work starts when this page says '
          'the deal is paid.');
      }
      return (mine: seller && !d.bitcoin && d.payoutReady == false && d.buyerGroupId == null,
        title: 'Waiting for the buyer to pay', text: 'Do not start before this page says the deal is paid.');
    case 'funding_held':
      return _wait('Agora staff check the payment', 'What arrived does not match the deal exactly. Staff accept it or send '
        'it back; you will be told.');
    case 'funded' || 'in_progress':
      final due = [for (final m in d.steps) if (m.state == 'delivered') m];
      final todo = [for (final m in d.steps) if (m.state == 'pending') m];
      if (d.steps.any((m) => m.state == 'payout_failed')) {
        return d.party ? _turn('A payment stopped', 'The payment partner could not make it. You can send it again below, '
          'to the same place.') : _wait('A payment stopped', 'The buyer or the seller can send it again.');
      }
      if (d.needsMySignature) return _turn('A Bitcoin payment waits for your signature', _signOnWeb);
      if (buyer && due.isNotEmpty) {
        final at = _earliest(due.map((m) => m.autoRelease));
        return _turn('Look at the delivery', 'Approve it, ask for changes, or open a dispute.'
          '${at == null ? '' : ' If you say nothing until ${timeWords(at)}, the seller is paid.'}');
      }
      if (seller && todo.isNotEmpty) {
        final at = _earliest(todo.map((m) => m.autoRefund));
        return _turn('Deliver the work', 'The deal is paid.${at == null ? ' Mark each step delivered when it is done.'
          : ' What is not delivered by ${timeWords(at)} goes back to the buyer.'}');
      }
      if (due.isNotEmpty) {
        return _wait("Waiting for the buyer's answer", 'If the buyer says nothing until the review time ends, the delivery '
          'is paid out by itself.');
      }
      if (todo.isNotEmpty) {
        return _wait("Waiting for the seller's delivery", 'You are told as soon as a step is delivered.');
      }
      return _wait('Money on its way', d.bitcoin ? 'The payment waits for a second signature or for the network.'
        : 'The payment partner is moving the money. Banks can take a few days.');
    case 'disputed':
      final x = d.dispute;
      if (d.needsMySignature) return _turn('A Bitcoin payment waits for your signature', _signOnWeb);
      final by = x?.decideBy == null ? '' : timeWords(x!.decideBy);
      if (arbiter && x?.decider == 'arbiter') {
        return _turn('Your decision is needed', 'Read both sides, then decide where the open money goes.'
          '${by.isEmpty ? '' : ' Please decide by $by.'}');
      }
      final who = switch (x?.decider) {
        'arbiter' => by.isEmpty ? 'The arbiter decides.' : 'The arbiter has until $by to decide.',
        'governance' => 'The group mediators decide.',
        _ => 'Agora staff, or a mediator they name, decide.' };
      return _wait('The money waits for a decision', '$who All time limits stand still. Both sides can still agree with '
        'each other at any time.');
    case 'settling':
      return _wait('Decided: money on its way', 'The payment partner is moving the money. Banks can take a few days.');
    case 'cancelled':
      return _wait('This deal was cancelled', 'Nobody owes anything on it. If a payment still arrives, it is sent back.');
    case 'closed' || 'released' || 'refunded':
      return _wait('This deal is finished', 'The history and the receipts stay here.');
  }
  return _wait(dealState(d.state), '');
}

const _fields = {
  'title': 'Title', 'description': 'Description', 'purpose': 'Kind of work', 'currency': 'Currency',
  'total_minor': 'Total price', 'card.deliverable': 'What is delivered', 'card.check': 'How it is checked',
  'card.licence': 'Licence', 'card.expertise': 'Expertise an arbiter needs',
  'card.review_window_hours': 'Time to review (hours)',
  'card.grace_hours': 'Extra time after the delivery date (hours)', 'card.delivery_deadline': 'Delivery date',
};
const _parts = {'amount_minor': 'price', 'description': 'description', 'condition': 'how it is accepted',
  'params': 'details of the check', 'deadline': 'date'};

/// The name of a changed term.
String changedField(String field) {
  final m = RegExp(r'^milestones\.(\d+)(?:\.(\w+))?$').firstMatch(field);
  if (m != null) {
    final part = m.group(2);
    return 'Step ${int.parse(m.group(1)!) + 1}${part == null ? '' : ': ${_parts[part] ?? part}'}';
  }
  return _fields[field] ?? capital(field.replaceFirst('card.', '').replaceAll('_', ' '));
}

/// A changed value as people read it.
String changedValue(String field, Object? v, String currency) {
  if (v == null || v == '' || (v is List && v.isEmpty) || (v is Map && v.isEmpty)) return 'nothing';
  if (field.endsWith('amount_minor') || field == 'total_minor') return moneyText(integer(v), currency);
  if (field.endsWith('deadline')) return date(v) == null ? '$v' : timeWords(date(v));
  if (field.endsWith('condition')) return conditionWords('$v');
  if (v is Map) {
    if (field == 'card.licence') {
      final share = v['transfer_share_bps'];
      final words = [str(v['terms']), if (share != null) '${percentText(integer(share))} of the named work passes to the buyer']
        .where((s) => s.isNotEmpty).join('. ');
      return words.isEmpty ? 'nothing' : words;
    }
    if (v['amount_minor'] != null) {
      return '${str(v['description'], 'a step')}, ${moneyText(integer(v['amount_minor']), currency)}';
    }
    return [for (final e in v.entries) '${'${e.key}'.replaceAll('_', ' ')}: ${e.value}'].join(', ');
  }
  return v is List ? v.join(', ') : '$v';
}

/// What happened. Entries that start with a capital have no actor.
const _done = {
  'created': 'made the draft', 'proposed': 'sent the terms to the other side', 'signed': 'signed the terms',
  'accepted': 'Both sides have signed', 'terms_changed': 'changed the terms', 'card_updated': 'updated the terms',
  'reopened': 'The deal is open for signing again', 'cancelled': 'cancelled the deal',
  'arbiter_nominated': 'named an arbiter', 'arbiter_accepted': 'accepted the arbiter role',
  'arbiter_declined': 'will not act as arbiter', 'arbiter_overdue': "The arbiter's time to decide ran out",
  'arbiter_draw_proposed': 'asked Agora to draw three arbiters', 'arbiter_struck': 'struck a drawn name',
  'pubkey_set': 'registered a public key', 'payout_address_set': 'set an address',
  'seller_account_set': 'connected a payout account', 'funding_vote_proposed': 'opened the group vote on paying',
  'funding_started': 'started the payment', 'funding_failed': 'The payment did not go through',
  'funding_held': 'What arrived did not match the deal', 'funding_reviewed': 'checked the payment',
  'funded': 'The deal was paid', 'late_funding_refunded': 'A late payment was sent back',
  'started': 'started the work', 'delivered': 'delivered a step', 'changes_requested': 'asked for changes',
  'review_reminder': 'The buyer was reminded to look at a delivery', 'release_approved': 'accepted a step',
  'release_signed': 'ordered a payment', 'milestone_released': 'A step was paid to the seller',
  'milestone_refunded': 'A step went back to the buyer', 'milestone_settled': 'A step was settled',
  'refund_reason': 'A refund was ordered', 'spend_prepared': 'A Bitcoin payment was prepared',
  'spend_signed': 'signed a Bitcoin payment', 'spend_rebuilt': 'prepared a Bitcoin payment again',
  'leftover_refund_prepared': 'prepared the return of left-over coins',
  'leftover_refunded': 'Left-over coins were returned', 'payout_failed': 'A payment stopped',
  'payout_retry': 'sent a payment again', 'payout_resumed': 'A payment was taken up again',
  'payout_reversed': 'The bank returned a payment',
  'payout_escalated': 'A payment failed several times; staff were told',
  'payout_mismatch': 'The partner reported a different amount; staff were told', 'disputed': 'opened a dispute',
  'dispute_note': 'added to the case', 'dispute_withdrawn': 'took the dispute back',
  'mediator_assigned': 'named a mediator',
  'resolution_needs_split': 'The mediators decided; staff work out the amounts',
  'resolution_applied': 'The dispute was decided', 'settlement_offered': 'offered how to divide the money',
  'settlement_withdrawn': 'took the offer back', 'settlement_declined': 'declined the offer',
  'settlement_agreed': 'accepted the offer', 'chargeback': "The buyer's bank opened a review of the card payment",
  'referee_recorded': 'The referee result was recorded', 'score_recorded': 'A score was recorded',
  'settled': 'All money is settled', 'released': 'Everything was paid out', 'refunded': 'Everything was refunded',
  'closed': 'The deal was closed', 'party_left': 'One side left Agora',
};

String eventWords(DealEvent e) {
  if (e.action == 'disputed' && e.by == 'system') return 'Agora handed the deal to staff for a decision';
  final said = _done[e.action] ?? e.action.replaceAll('_', ' ');
  if (RegExp('^[A-Z]').hasMatch(said)) return said;
  return '${capital(roleWords(e.by, mine: e.yours ? e.by : null))} $said';
}

/// The step, the reason or the numbers of one entry.
String eventDetail(DealEvent e, Deal d) {
  final data = e.data;
  final step = d.steps.where((m) => m.id == data['milestone_id']).firstOrNull;
  return [
    if (step != null && d.steps.length > 1) 'Step ${step.position + 1}: ${step.description}',
    if (e.action == 'cancelled' && data['reason'] is String) data['reason']! as String,
    if (data['changes'] is List) [for (final c in objList(data['changes'])) changedField(str(c['field']))].join(', '),
    if (data['buyer_bps'] is int) '${percentText(data['buyer_bps']! as int)} to the buyer, '
      '${percentText(10000 - (data['buyer_bps']! as int))} to the seller',
    timeWords(e.at),
  ].where((s) => s.isNotEmpty).join(' · ');
}
