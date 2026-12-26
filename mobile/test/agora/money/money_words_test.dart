import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:zulip/agora/money/deal_words.dart';
import 'package:zulip/agora/money/deals_api.dart';
import 'package:zulip/agora/money/idea_terms.dart';
import 'package:zulip/agora/money/ideamarket_api.dart';
import 'package:zulip/agora/money/ideamarket_words.dart';
import 'package:zulip/agora/money/lookthenpay_api.dart';
import 'package:zulip/agora/money/lookthenpay_words.dart';
import 'package:zulip/agora/money/money_text.dart';

import 'money_fixtures.dart';

void main() {
  test('amounts are exact', () {
    check(moneyText(125000, 'CAD')).equals('1,250.00\u00a0CAD');
    check(moneyText(-300, 'USD')).equals('\u22123.00\u00a0USD');
    check(moneyText(5, 'USD')).equals('0.05\u00a0USD');
    check(moneyText(1500, 'JPY')).equals('1,500\u00a0JPY');
    check(moneyText(250000, 'BTC')).equals('0.00250000\u00a0BTC');
    check(signedMoney(1250, 'USD')).equals('+12.50\u00a0USD');
    for (final (t, v) in [('25', 2500), ('25.5', 2550), ('1,250.00', 125000), ('25,50', 2550), ('0', 0)]) {
      check(because: t, parseAmount(t, 'USD')).equals(v);
    }
    for (final t in ['', 'abc', '1.234', '-5', '1,2,3', '1e5']) {
      check(because: t, parseAmount(t, 'USD')).isNull();
    }
    check(percentText(250)).equals('2.5%');
    check(percentText(10000)).equals('100%');
    check(bpsOf('33.33')).equals(3333);
    check(bpsOf('100.01')).isNull();
    check(bpsOf('')).isNull();
    check(calendarDay('2026-12-01')).equals('1 Dec 2026');
    check(monthWords('2026-12')).equals('December 2026');
    check(monthWords('odd')).equals('odd');
  });

  test('a division adds up, and leaves settled money alone', () {
    final d = Deal(deal({'state': 'in_progress', 'milestones': [step('a', 0, 333, 'x'), step('b', 1, 100, 'y'),
      step('c', 2, 999, 'z', {'state': 'released'}), step('e', 3, 777, 'z', {'state': 'releasing'})]}));
    for (final bps in [0, 1, 3333, 5000, 9999, 10000]) {
      final s = splitOf(d, bps);
      check(because: '$bps', s.buyer + s.seller + s.fee).equals(433);
    }
    check(splitOf(d, 10000)).equals((buyer: 433, seller: 0, fee: 0));
    // 3% of 333 and of 100, each half up.
    check(splitOf(d, 0)).equals((buyer: 0, seller: 420, fee: 13));
  });

  test('every state of a deal has a next step for every role', () {
    for (final s in ['draft', 'proposed', 'accepted', 'funding_held', 'funded', 'in_progress', 'disputed', 'settling',
        'released', 'refunded', 'closed', 'cancelled']) {
      for (final r in ['buyer', 'seller', 'arbiter']) {
        final n = nextOf(Deal(deal({'state': s, 'your_role': r, if (s == 'disputed') 'dispute': dispute()})));
        check(because: '$s $r', n.title).isNotEmpty();
        check(because: '$s $r', n.text).isNotEmpty();
        check(dealState(s)).not((x) => x.contains('_'));
      }
    }
  });

  test('whose turn it is', () {
    bool mine(J d) => nextOf(Deal(d)).mine;
    check(mine(deal())).isTrue();
    check(mine(deal({'buyer_signed': true}))).isFalse();
    check(mine(inReview())).isTrue();
    check(mine(inReview({'your_role': 'seller'}))).isFalse();
    check(mine(toDeliver())).isTrue();
    check(mine(toDecide())).isTrue();
    check(mine(disputed())).isTrue(); // an offer to answer
    check(mine(inReview({'contested': true}))).isFalse();
    check(mine(deal({'state': 'accepted', 'your_role': 'buyer'}))).isTrue();
    check(nextOf(Deal(deal({'state': 'accepted'}))).text).contains('Agora website');
  });

  test('changed terms in words', () {
    check(changedField('milestones.0.amount_minor')).equals('Step 1: price');
    check(changedField('card.licence')).equals('Licence');
    check(changedValue('total_minor', 30000, 'USD')).equals('300.00\u00a0USD');
    check(changedValue('card.licence', {'terms': 'CC0'}, 'USD')).equals('CC0');
    check(changedValue('card.licence', null, 'USD')).equals('nothing');
    check(eventWords(DealEvent(const {'action': 'signed', 'by': 'buyer', 'yours': true}))).equals('You signed the terms');
    check(eventWords(DealEvent(const {'action': 'something_new', 'by': 'seller'})))
      .equals('The seller something new');
  });

  test('purchase words fit both sides and every next step', () {
    for (final n in ['hand_over', 'wait_for_file', 'pay', 'wait_for_payment', 'check', 'wait_for_decision', 'retry',
        'download', 'done']) {
      for (final r in ['buyer', 'seller']) {
        check(because: n, purchaseNext(Purchase(purchase({'next': n, 'role': r})), 'Kwame').title).isNotEmpty();
      }
    }
    final failed = Purchase(purchase({'state': 'refunded', 'next': 'done', 'results': {'a1': true, 'a2': false}}));
    check(purchaseNext(failed, 'Kwame').text).startsWith('One claim did not pass.');
    check(purchaseYourTurn(Purchase(readyToSave()))).isTrue();
    check(purchaseYourTurn(Purchase(readyToSave({'history': [{'step': 'downloaded', 'at': when}]})))).isFalse();
  });

  test('idea terms: what is typed is what is sent, or a plain reason', () {
    final d = TermsDraft(IdeaTerms(terms));
    check(d.read()).isA<Map<String, Object?>>().deepEquals({'revenue_share_pct': 5.0, 'years': 5, 'cap_minor': null,
      'credit': true, 'credit_share_pct': null, 'amount_minor': 50000, 'currency': 'EUR', 'note': ''});
    d.pct = '26';
    check(d.read()).isA<String>().contains('up to 25');
    d..pct = '2,5'..years = '0';
    check(d.read()).isA<String>().contains('years');
    d..years = '3'..cap = 'lots';
    check(d.read()).isA<String>().contains('cap');
    d..cap = ''..amount = '10000.01';
    check(d.read()).isA<String>().contains('at most');
    d..amount = ''..revenue = false;
    check(d.read()).isA<String>().contains('share of the credit');
    d.share = '30';
    check(d.read()).isA<Map<String, Object?>>()..['revenue_share_pct'].equals(0)..['credit_share_pct'].equals(30);
  });

  test('a match in words, for both sides and every state', () {
    for (final s in ['invited', 'proposed', 'accepted', 'signed', 'declined', 'withdrawn', 'expired']) {
      for (final r in ['owner', 'builder']) {
        final m = IdeaMatch(match({'status': s, 'role': r}));
        check(because: s, matchNext(m, 'Kwame').title).isNotEmpty();
        check(because: s, matchPath(m)).isNotEmpty();
      }
    }
    check(overlapWords({'answers': {'q': 'No, it does not'}})).startsWith('No:');
    check(overlapWords({'q': true})).startsWith('Yes:');
    check(overlapWords(null)).contains('no clear answer');
  });
}
