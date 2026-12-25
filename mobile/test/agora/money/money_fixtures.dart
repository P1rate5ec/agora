import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';

import '../fake_http.dart';

/// One wallet, deal, purchase and idea for every side and state, in the shapes the server sends (the same examples as
/// the web's mock, web/src/lib/api/mock). The member looking is `u1`, Ada.

typedef J = Map<String, Object?>;

const when = '2026-12-20T10:00:00Z';
const hash = '9f2c1c0e7a5b4d3f8e6a7b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e';
const people = {'u1': {'name': 'Ada Okafor'}, 'u2': {'name': 'Grace Lindqvist'}, 'u3': {'name': 'Lin Haoran'},
  'u4': {'name': 'Kwame Mensah'}, 'u7': {'name': 'Noor Haddad'}, 'g1': {'name': 'Bayes club', 'is_group': true}};

http.Response refuse(int status, String detail) => http.Response('{"detail":"$detail"}', status,
  headers: {'content-type': 'application/json'});

// ---- payments

const config = {'mode': 'simulated', 'paused': false,
  'mode_text': 'Practice payments: nothing is charged and no real money moves.'};

J wallet({String id = 'w1', int balance = 123450, String currency = 'USD', String? low}) => {'wallet_id': id,
  'balance_minor': balance, 'currency': currency, 'notice': 'Funds are held by the payment partner, not by Agora.',
  'low_threshold_minor': 1000, 'grace_days': 7, 'low_since': low};

J share({String id = 'c1', String user = 'u1', String status = 'open', int amount = 1250, String? paidBy,
    bool pool = false}) => {'contribution_id': id, 'group_id': 'g1', 'group_name': 'Bayes club', 'plan_id': 'p1',
  'plan_name': 'Shared server', 'period': '2026-12', 'user_id': user, 'amount_minor': amount, 'currency': 'USD',
  'status': status, 'paid_by': paidBy, 'pool_requested': pool};

J plan({String status = 'active', String id = 'p1'}) => {'plan_id': id, 'group_id': 'g1', 'name': 'Shared server',
  'mode': 'equal', 'monthly_amount_minor': 3750, 'currency': 'USD', 'status': status,
  'amounts': {'u1': 1250, 'u2': 1250}, 'uncovered_minor': 1250, 'left_member_ids': ['u9'],
  'next_charge_date': status == 'active' ? '2027-01-01' : null};

J groupWallets({bool manage = true, bool vote = false, bool archived = false}) => {'group_id': 'g1',
  'group_name': 'Bayes club', 'archived': archived, 'can_manage': manage, 'changes_need_vote': vote,
  'wallets': [wallet(id: 'w2', balance: 4200, low: when)]};

J entry(String id, String kind, int amount, int after, {String memo = ''}) => {'entry_id': id, 'kind': kind,
  'amount_minor': amount, 'balance_after_minor': after, 'currency': 'USD', 'memo': memo, 'created_at': when};

J statement({String? next}) => {'entries': [entry('e2', 'charge', -1250, 123450, memo: 'Shared server, December 2026'),
  entry('e1', 'credit', 124700, 124700)], 'next_cursor': next, 'count': 2, 'in_minor': 124700, 'out_minor': 1250};

const topup = {'checkout_id': 't1', 'amount_minor': 124700, 'currency': 'USD', 'method': 'card', 'state': 'paid',
  'refunded_minor': 0, 'mine': true, 'simulated': true, 'created_at': when};

// ---- deals

J step(String id, int position, int amount, String what, [J more = const {}]) => {'id': id, 'position': position,
  'amount_minor': amount, 'description': what, 'condition': 'both_sign_off', 'params': <String, Object?>{},
  'deadline': null, 'state': 'pending', 'evidence': null, 'payout': <String, Object?>{},
  'check': {'automatic': false, 'passed': false, 'why': ''}, 'auto_release_at': null, 'auto_refund_at': null, ...more};

J deal([J more = const {}]) {
  final steps = (more['milestones'] as List?) ?? [step('m1', 0, 40000, 'Data cleaning'),
    step('m2', 1, 80000, 'Final analysis')];
  return {'id': 'd1', 'state': 'proposed', 'title': 'Re-analyse the soil core dataset',
    'description': 'Mixed-effects re-analysis with code.', 'purpose': 'analysis', 'rail': 'card', 'currency': 'USD',
    'total_minor': steps.fold<int>(0, (s, m) => s + ((m as Map)['amount_minor'] as int)), 'fee_bps': 300,
    'buyer_id': 'u1', 'buyer_group_id': null, 'seller_id': 'u2', 'buyer_signed': false, 'seller_signed': true,
    'your_role': 'buyer', 'people': people, 'terms_digest': 'digest-1', 'notice': 'Agora never holds the money.',
    'arbiter': {'user_id': 'u3', 'status': 'accepted'}, 'arbiter_draw': null, 'dispute': null, 'settlement': null,
    'spends': <Object>[], 'open_minor': 120000, 'contested': false, 'keys_fixed': false, 'payout_ready': true,
    'last_change': null, 'initiated_by_agent': null, 'updated_at': when,
    'card': {'deliverable': 'R notebook and a report', 'licence': {'terms': 'CC-BY-4.0 for the code'},
      'review_window_hours': 72, 'grace_hours': 24, 'delivery_deadline': '2027-01-20T10:00:00Z',
      'expertise': ['R', 'lme4']},
    ...more, 'milestones': steps};
}

J delivered([J more = const {}]) => step('m1', 0, 60000, 'Labels for 2,000 photos', {'state': 'delivered',
  'auto_release_at': '2026-12-28T10:00:00Z', 'evidence': {'note': 'Done. 14 photos were too dark.',
    'delivered_at': when, 'sha256': [hash]}, ...more});

/// Paid, one step delivered: the buyer looks at it.
J inReview([J more = const {}]) => deal({'state': 'in_progress', 'buyer_signed': true, 'open_minor': 60000,
  'milestones': [delivered()], ...more});

/// The seller has work to do.
J toDeliver([J more = const {}]) => deal({'state': 'in_progress', 'your_role': 'seller', 'buyer_id': 'u4',
  'seller_id': 'u1', 'buyer_signed': true, 'open_minor': 20000, 'milestones': [step('m1', 0, 20000, 'Clean series', {
    'auto_refund_at': '2026-12-30T10:00:00Z', 'evidence': {'rounds': 1, 'changes_due': '2026-12-29T10:00:00Z',
      'changes': [{'note': 'March 2024 is missing in the file.', 'at': when}]}})], ...more});

J note(String role, String text, {bool yours = false}) => {'role': role, 'text': text, 'file_hashes': [hash],
  'yours': yours, 'at': when};

J dispute([J more = const {}]) => {'id': 'x1', 'open': true, 'opened_by_role': 'buyer', 'opened_at': when,
  'decide_by': '2027-01-05T10:00:00Z', 'decider': 'staff', 'mediator_named': false, 'can_withdraw': true,
  'resolution': null, 'notes': [note('buyer', 'The northern sites are missing.', yours: true),
    note('seller', 'Their coordinates were never sent.')], ...more};

J disputed([J more = const {}]) => inReview({'state': 'disputed', 'dispute': dispute(),
  'settlement': {'id': 'o1', 'by_role': 'seller', 'buyer_bps': 4000, 'open_minor': 60000,
    'note': 'I keep the part that is done.', 'at': when}, ...more});

/// The arbiter has to decide.
J toDecide() => inReview({'state': 'disputed', 'your_role': 'arbiter', 'buyer_id': 'u2', 'seller_id': 'u4',
  'arbiter': {'user_id': 'u1', 'status': 'accepted'}, 'dispute': dispute({'decider': 'arbiter', 'can_withdraw': false})});

const row = {'id': 'd1', 'title': 'Re-analyse the soil core dataset', 'state': 'proposed', 'total_minor': 120000,
  'currency': 'USD', 'your_role': 'buyer', 'with_name': 'Grace Lindqvist', 'buyer_group_id': null, 'your_turn': true,
  'updated_at': when};

const mediatorCase = {'dispute_id': 'x9', 'deal_id': 'd9', 'title': 'Build a sampling map', 'deliverable': 'A map',
  'statement': 'It is late.', 'undecided_minor': 50000, 'currency': 'USD', 'notes': <Object>[],
  'milestones': [{'description': 'Interactive map', 'amount_minor': 50000, 'state': 'delivered',
    'delivery_note': 'Map and tiles.', 'files': <String>[]}]};

const audit = [
  {'action': 'created', 'by': 'buyer', 'yours': true, 'data': <String, Object?>{}, 'at': when},
  {'action': 'proposed', 'by': 'buyer', 'yours': true, 'data': <String, Object?>{}, 'at': when},
  {'action': 'signed', 'by': 'seller', 'yours': false, 'data': <String, Object?>{}, 'at': when}];

const receipts = [{'kind': 'funding', 'amount_minor': 60000, 'fee_minor': 1800, 'fee_invoiced': true,
  'network_fee_minor': 0, 'currency': 'USD', 'status': 'paid', 'milestone_id': null, 'at': when}];

// ---- Look Then Pay

const _file = {'description': 'Counts from six stations over half a year.', 'kind': 'dataset', 'format': 'csv',
  'licence': 'CC-BY-4.0', 'file_name': 'plankton.csv', 'file_size': 4710};
const _claims = [{'id': 'a1', 'kind': 'row_count_at_least', 'params': {'min': 100}, 'text': 'The file has at least 100 rows'},
  {'id': 'a2', 'kind': 'no_missing_values', 'params': <String, Object?>{}, 'text': 'No values are missing'}];

J listing([J more = const {}]) => {'id': 'l1', 'seller_id': 'u4', 'title': 'Plankton counts, six stations',
  'descriptor': _file, 'assertions': _claims, 'price_minor': 2500, 'currency': 'USD', 'state': 'listed', 'mine': false,
  'my_purchase_id': null, 'revision': 1, 'created_at': when, ...more};

J purchase([J more = const {}]) => {'id': 'b1', 'listing_id': 'l1', 'buyer_id': 'u1', 'seller_id': 'u4', 'role': 'buyer',
  'state': 'deposited', 'deal_id': 'd1', 'results': <String, Object?>{}, 'title': 'Plankton counts, six stations',
  'descriptor': _file, 'assertions': _claims, 'artifact_sha256': hash, 'price_minor': 2500, 'currency': 'USD',
  'money': 'held', 'next': 'check', 'can_stop': true, 'package': {'size': 4738},
  'history': [{'step': 'requested', 'at': when}, {'step': 'deposited', 'at': when}, {'step': 'funded', 'at': when}],
  'expires_at': '2026-12-30T10:00:00Z', ...more};

J readyToSave([J more = const {}]) => purchase({'state': 'exchanged', 'money': 'paid_out', 'next': 'download',
  'can_stop': false, 'results': {'a1': true, 'a2': true}, ...more});

// ---- Idea Market

const terms = {'revenue_share_pct': 5, 'years': 5, 'cap_minor': null, 'credit': true, 'note': '', 'amount_minor': 50000,
  'currency': 'EUR', 'credit_share_pct': null};

J idea([J more = const {}]) => {'id': 'i1', 'title': 'Self-healing field notebooks', 'owner_id': 'u4',
  'teaser': 'Paper notebooks that notice a smudged entry and rebuild it from the pages around it.',
  'fields': ['Ecology', 'Materials science'], 'status': 'sealed', 'terms': terms, 'created_at': when, 'version': 1,
  'scores': {'count': 2, 'overall': 3.7, 'novelty': 4.5, 'specificity': 3.0, 'feasibility': 3.5}, 'prior_art': null,
  'mine': false, 'matching_enabled': true, 'full_text': null, 'full_text_visible': false, 'my_score': null,
  'can_score': true, 'score_block': '', ...more};

J myIdea([J more = const {}]) => idea({'id': 'i2', 'title': 'Plankton counts from ferry windows', 'owner_id': 'u1',
  'mine': true, 'full_text': 'Mount a cheap line-scan camera behind the seawater intake window.',
  'full_text_visible': true, 'can_score': false, 'prior_art': {'novelty': 0.62, 'checked_at': when,
    'similar': [{'source': 'agora:idea:i1', 'title': 'Self-healing field notebooks', 'score': 0.38}]}, ...more});

const agreement = 'AGORA IDEA AGREEMENT\n1. The originator reveals the full idea after both have signed.\n'
  '2. The builder keeps it confidential.';

J match([J more = const {}]) => {'id': 'k1', 'status': 'accepted', 'idea_id': 'i1', 'idea': idea(), 'role': 'builder',
  'owner_id': 'u4', 'builder_id': 'u1', 'pitch': 'I have a workshop to test in.', 'terms': terms, 'terms_by_me': false,
  'agreement': agreement, 'agreement_sha256': 'sha-1', 'owner_signed': true, 'builder_signed': false,
  'overlap_check': 'skipped', 'overlap': null, 'overlap_available': true, 'deal_id': null, 'deal_state': null,
  'payments_available': true, 'expires_at': '2027-01-20T10:00:00Z', 'reads': null, ...more};

J signedMatch([J more = const {}]) => match({'status': 'signed', 'builder_signed': true,
  'reads': {'count': 2, 'first_at': when}, ...more});

// ---- the server

J page(List<Object?> items, {Object? next, J more = const {}}) => {'items': items, 'next_cursor': next, ...more};

/// Adds an answer for every money screen to [fake].
void moneyRoutes(FakeBackend fake) {
  void on(String path, Object? body) => fake.on('GET /v1$path', body);
  on('/payments/config', config);
  on('/payments/me/wallets', [wallet()]);
  on('/payments/me/contributions', [share()]);
  on('/payments/pool', wallet(id: 'wp', balance: 9900));
  on('/payments/groups/g1/wallets', groupWallets());
  on('/payments/groups/g1/contributions', [share(), share(id: 'c2', user: 'u2', status: 'paid', paidBy: 'u1')]);
  on('/payments/groups/g1/plans', [plan(), plan(id: 'p2', status: 'paused')]);
  on('/payments/wallets/w1/statement', statement());
  on('/payments/wallets/w1/topups', [topup]);
  on('/escrow/deals', [row, {...row, 'id': 'd2', 'title': 'Clean two years of buoy data', 'state': 'in_progress',
    'your_role': 'seller', 'your_turn': false}, {...row, 'id': 'd3', 'title': 'Proofread a methods section',
    'state': 'closed', 'your_turn': false}]);
  on('/escrow/disputes/mine', <Object>[]);
  on('/escrow/options', {'max_change_rounds': 3});
  for (final (id, d) in [('d1', deal()), ('review', inReview()), ('deliver', toDeliver()), ('dispute', disputed()),
      ('decide', toDecide())]) {
    on('/escrow/deals/$id', {...d, 'id': id});
    on('/escrow/deals/$id/audit', audit);
    on('/escrow/deals/$id/receipts', receipts);
  }
  on('/lookthenpay/listings', page([listing(), listing({'id': 'l2', 'mine': true, 'seller_id': 'u1',
    'state': 'withdrawn'})]));
  on('/lookthenpay/listings/l1', listing());
  on('/lookthenpay/listings/l2', listing({'id': 'l2', 'mine': true, 'seller_id': 'u1'}));
  on('/lookthenpay/purchases', page([purchase()]));
  on('/lookthenpay/purchases/b1', purchase());
  on('/lookthenpay/purchases/b2', readyToSave({'id': 'b2'}));
  on('/ideamarket/ideas', page([idea(), myIdea()], more: {'matching_enabled': true}));
  on('/ideamarket/ideas/i1', idea());
  on('/ideamarket/ideas/i2', myIdea());
  on('/ideamarket/ideas/i2/scores', page([{'novelty': 4, 'specificity': 4, 'feasibility': 5, 'current': true,
    'note': 'Have you thought about fouling on the window?'}]));
  on('/ideamarket/matches', page([match()]));
  on('/ideamarket/matches/k1', match());
  on('/ideamarket/matches/k2', signedMatch({'id': 'k2'}));
  on('/ideamarket/scores/mine', page([{'idea': idea(), 'score': {'novelty': 3, 'specificity': 4, 'feasibility': 2,
    'current': false}}]));
}

const moneyModules = ['payments', 'escrow', 'lookthenpay', 'ideamarket'];

/// A server with only these modules on.
FakeBackend moneyServer({List<String> modules = moneyModules}) {
  final fake = FakeBackend();
  moneyRoutes(fake);
  void on(String path, Object? body) => fake.on('GET /v1$path', body);
  for (final id in const ['u2', 'u3', 'u4', 'u7']) {
    on('/profile/$id', {'user_id': id, 'display_name': people[id]!['name']});
  }
  on('/profile/me', {'user_id': 'u1', 'display_name': 'Ada Okafor'});
  on('/groups', [{'id': 'g1', 'name': 'Bayes club', 'my_role': 'admin'}]);
  on('/account/me', {'user_id': 'u1', 'age_checked': true, 'adult_confirmed': true, 'status': 'active'});
  on('/groups/g1/members', [{'user_id': 'u1', 'display_name': 'Ada Okafor', 'role': 'admin'},
    {'user_id': 'u2', 'display_name': 'Grace Lindqvist', 'role': 'member'}]);
  fake.on('GET /v1/features', {'modules': {for (final f in modules) f: 'beta'}, 'staff': false});
  return fake;
}

/// A screen tall enough to show a whole page at once, for tests about what is on it.
void useTallPhone(WidgetTester tester) {
  tester.view.physicalSize = const Size(400, 6000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

/// Pull to refresh.
Future<void> refresh(WidgetTester tester) async {
  unawaited(tester.state<RefreshIndicatorState>(find.byType(RefreshIndicator).first).show());
  await tester.pumpAndSettle();
}
