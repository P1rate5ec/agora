/// Deals between members (`services/agora/modules/escrow`: router.py, case_routes.py). Members read "Deals"; the module
/// keeps its own name.
///
/// Nothing here pays into a deal, sets a payout account, or handles a key: the card page, the group's vote on paying and
/// every Bitcoin step stay on the Agora website.
library;

import '../api/json_http.dart';

const _v = '/v1/escrow';
String _e(String s) => Uri.encodeComponent(s);

extension type DealRow(Json j) {
  String get id => str(j['id']);
  String get title => str(j['title'], 'Deal');
  String get state => str(j['state']);
  int get total => integer(j['total_minor']);
  String get currency => str(j['currency'], 'USD');
  String get role => str(j['your_role']);
  String get withName => str(j['with_name']);
  bool get forGroup => j['buyer_group_id'] != null;
  bool get yourTurn => boolean(j['your_turn']);
  DateTime? get updatedAt => date(j['updated_at']);
}

/// One step of a deal, with what was delivered and where its money is.
extension type DealStep(Json j) {
  String get id => str(j['id']);
  int get position => integer(j['position']);
  int get amount => integer(j['amount_minor']);
  String get description => str(j['description']);
  String get condition => str(j['condition'], 'both_sign_off');
  String get state => str(j['state']);
  DateTime? get deadline => date(j['deadline']);
  DateTime? get autoRelease => date(j['auto_release_at']);
  DateTime? get autoRefund => date(j['auto_refund_at']);
  String? get agreedFile => strOrNull(obj(j['params'])['sha256']);

  Json get _evidence => obj(j['evidence']);
  DateTime? get deliveredAt => date(_evidence['delivered_at']);
  String get note => str(_evidence['note']);
  List<String> get files => strList(_evidence['sha256']);
  int get rounds => integer(_evidence['rounds']);
  DateTime? get changesDue => date(_evidence['changes_due']);
  List<(String, DateTime?)> get changes =>
    [for (final c in objList(_evidence['changes'])) (str(c['note']), date(c['at']))];

  Json get _check => obj(j['check']);
  bool get checked => boolean(_check['automatic']);
  bool get checkPassed => boolean(_check['passed']);
  String get checkWhy => str(_check['why']);

  Json get payout => obj(j['payout']);
}

extension type CaseNote(Json j) {
  String get role => str(j['role']);
  String get text => str(j['text']);
  List<String> get files => strList(j['file_hashes']);
  bool get yours => boolean(j['yours']);
  DateTime? get at => date(j['at']);
}

extension type DealDispute(Json j) {
  bool get open => boolean(j['open']);
  String? get openedBy => strOrNull(j['opened_by_role']);
  DateTime? get openedAt => date(j['opened_at']);
  DateTime? get decideBy => date(j['decide_by']);
  String? get decider => strOrNull(j['decider']);
  bool get mediatorNamed => boolean(j['mediator_named']);
  bool get canWithdraw => boolean(j['can_withdraw']);
  Json? get resolution => j['resolution'] is Map ? obj(j['resolution']) : null;
  List<CaseNote> get notes => [for (final n in objList(j['notes'])) CaseNote(n)];
}

extension type DealOffer(Json j) {
  String get id => str(j['id']);
  String get byRole => str(j['by_role']);
  int get buyerBps => integer(j['buyer_bps']);
  int get open => integer(j['open_minor']);
  String get note => str(j['note']);
  DateTime? get at => date(j['at']);
}

extension type ArbiterDraw(Json j) {
  List<String> get candidates => strList(j['candidates']);
  List<String> get available => strList(j['available']);
  String? get youStruck => strOrNull(j['you_struck']);
  bool get done => boolean(j['done']);
}

extension type Deal(Json j) {
  String get id => str(j['id']);
  String get title => str(j['title'], 'Deal');
  String get state => str(j['state']);
  String get description => str(j['description']);
  String get rail => str(j['rail'], 'card');
  bool get bitcoin => rail == 'crypto';
  String get currency => str(j['currency'], 'USD');
  int get total => integer(j['total_minor']);
  int get feeBps => integer(j['fee_bps']);
  String? get feeMode => strOrNull(j['fee_mode']);

  /// The fee lines of this deal (the seller's).
  List<FeeLine> get fees => [for (final f in objList(j['fees'])) FeeLine(f)];

  Json get _licence => obj(obj(j['card'])['licence']);

  /// Registered works the signed terms name.
  List<String> get works => strList(_licence['ipregistry_record_ids']);

  /// The part of each named work that passes to the buyer, in basis points; null when ownership stays as it is.
  int? get transferBps => _licence['transfer_share_bps'] == null ? null : integer(_licence['transfer_share_bps']);
  String? get buyerId => strOrNull(j['buyer_id']);
  String? get buyerGroupId => strOrNull(j['buyer_group_id']);
  String get sellerId => str(j['seller_id']);
  bool get buyerSigned => boolean(j['buyer_signed']);
  bool get sellerSigned => boolean(j['seller_signed']);
  String get role => str(j['your_role']);
  String get notice => str(j['notice']);

  /// The version of the terms on this screen; a signature counts for exactly this one.
  String? get digest => strOrNull(j['terms_digest']);

  Json get card => obj(j['card']);
  List<DealStep> get steps => [for (final m in objList(j['milestones'])) DealStep(m)];
  Json? get lastChange => j['last_change'] is Map ? obj(j['last_change']) : null;
  int get open => integer(j['open_minor']);
  bool get contested => boolean(j['contested']);
  bool get keysFixed => boolean(j['keys_fixed']);
  String? get address => strOrNull(j['address']);

  /// Null when the server did not say.
  bool? get payoutReady => j['payout_ready'] is bool ? j['payout_ready'] as bool : null;

  String? get arbiterId => arbiterStatus == null ? null : strOrNull(obj(j['arbiter'])['user_id']);
  String? get arbiterStatus => strOrNull(obj(j['arbiter'])['status']);
  ArbiterDraw? get draw => j['arbiter_draw'] is Map ? ArbiterDraw(obj(j['arbiter_draw'])) : null;
  DealDispute? get dispute => j['dispute'] is Map ? DealDispute(obj(j['dispute'])) : null;
  DealOffer? get offer => j['settlement'] is Map ? DealOffer(obj(j['settlement'])) : null;
  Json? get fundingVote => j['funding_vote'] is Map ? obj(j['funding_vote']) : null;
  String? get draftedByAgent => strOrNull(j['initiated_by_agent']);

  bool get party => role == 'buyer' || role == 'seller';

  String nameOf(String? id) => id == null ? 'Nobody' : str(obj(obj(j['people'])[id])['name'], 'A member');
  String get buyerName => nameOf(buyerGroupId ?? buyerId);
  String get sellerName => nameOf(sellerId);

  /// A Bitcoin payment waits for this person's own signature (made on the website, with their own wallet).
  bool get needsMySignature => objList(j['spends']).any((s) {
    if (s['status'] != 'pending' || strList(s['signed']).contains(role)) return false;
    return strList(s['needs']).contains(role)
      || (s['any_second_key'] == true && const ['buyer', 'seller', 'arbiter'].contains(role));
  });
}

extension type DealEvent(Json j) {
  String get action => str(j['action']);
  String? get by => strOrNull(j['by']);
  bool get yours => boolean(j['yours']);
  Json get data => obj(j['data']);
  DateTime? get at => date(j['at']);
}

extension type Receipt(Json j) {
  String get kind => str(j['kind']);
  int get amount => integer(j['amount_minor']);
  int get fee => integer(j['fee_minor']);
  bool get feeInvoiced => boolean(j['fee_invoiced']);
  int get networkFee => integer(j['network_fee_minor']);
  String get currency => str(j['currency'], 'USD');
  String get status => str(j['status']);
  String? get stepId => strOrNull(j['milestone_id']);
  DateTime? get at => date(j['at']);
}

/// Agora's fee on one accepted step of a card sale, as the seller sees it.
extension type FeeLine(Json j) {
  String get id => str(j['id']);
  String get dealTitle => str(j['deal_title'], 'Fee on this deal');
  int get amount => integer(j['amount_minor']);
  String get currency => str(j['currency'], 'USD');
  String get status => str(j['status']);
  String? get stepId => strOrNull(j['milestone_id']);
  String? get invoice => strOrNull(j['invoice_ref']);
  DateTime? get at => date(j['at']);

  /// Not yet paid to Agora.
  bool get open => status == 'due' || status == 'invoiced';
}

/// A dispute staff named this member to decide, about a deal that is not theirs.
extension type MediatorCase(Json j) {
  String get disputeId => str(j['dispute_id']);
  String get title => str(j['title'], 'Deal');
  String get deliverable => str(j['deliverable']);
  String get statement => str(j['statement']);
  int get undecided => integer(j['undecided_minor']);
  String get currency => str(j['currency'], 'USD');
  List<CaseNote> get notes => [for (final n in objList(j['notes'])) CaseNote(n)];
  List<Json> get steps => objList(j['milestones']);
}

class DealsApi {
  DealsApi(this.http);

  final JsonHttp http;

  static String _deal(String id) => '$_v/deals/${_e(id)}';
  static String _step(String id, String step) => '${_deal(id)}/milestones/${_e(step)}';

  Future<List<DealRow>> deals() async => [for (final d in objList(await http.get('$_v/deals'))) DealRow(d)];
  Future<Deal> deal(String id) async => Deal(obj(await http.get(_deal(id))));
  Future<List<DealEvent>> history(String id) async =>
    [for (final e in objList(await http.get('${_deal(id)}/audit'))) DealEvent(e)];
  Future<List<Receipt>> receipts(String id) async =>
    [for (final r in objList(await http.get('${_deal(id)}/receipts'))) Receipt(r)];

  /// My own fees on everything I have sold by card (the newest 200).
  Future<List<FeeLine>> fees() async =>
    [for (final f in objList(obj(await http.get('$_v/fees'))['lines'])) FeeLine(f)];

  /// The name of a registered work in the IP registry, or null when it cannot be read.
  Future<String?> workName(String id) =>
    http.get('/v1/ipregistry/titles/${_e(id)}').then((v) => strOrNull(obj(v)['title']), onError: (Object _) => null);

  /// How often a buyer may ask for changes to one step.
  Future<int> maxChangeRounds() async {
    final n = integer(obj(await http.get('$_v/options'))['max_change_rounds']);
    return n > 0 ? n : 3;
  }

  // ---- before payment
  Future<void> propose(String id) => http.post('${_deal(id)}/propose');

  /// [digest]: of the terms on the signer's screen; the server refuses a signature on an older version.
  Future<void> sign(String id, String? digest) =>
    http.post('${_deal(id)}/sign', body: {'terms_digest': ?digest});
  Future<void> cancel(String id, String reason) => http.post('${_deal(id)}/cancel', body: {'reason': reason});

  // ---- the work
  Future<void> deliver(String id, String step, String note, List<String> hashes) =>
    http.post('${_step(id, step)}/deliver', body: {'note': note, 'file_hashes': hashes});
  Future<void> approve(String id, String step) => http.post('${_step(id, step)}/approve');
  Future<void> askForChanges(String id, String step, String note) =>
    http.post('${_step(id, step)}/request-changes', body: {'note': note});
  Future<void> releaseOnCheck(String id, String step) => http.post('${_step(id, step)}/release-on-check');
  Future<void> retryPayout(String id, String step) => http.post('${_step(id, step)}/retry-payout');

  // ---- disputes and agreements
  Future<void> openDispute(String id, String statement, List<String> hashes) =>
    http.post('${_deal(id)}/dispute', body: {'statement': statement, 'file_hashes': hashes});
  Future<void> addToCase(String id, String statement, List<String> hashes) =>
    http.post('${_deal(id)}/dispute/notes', body: {'statement': statement, 'file_hashes': hashes});
  Future<void> withdrawDispute(String id) => http.post('${_deal(id)}/dispute/withdraw');
  Future<void> offer(String id, int buyerBps, String note) =>
    http.post('${_deal(id)}/settlement', body: {'buyer_bps': buyerBps, 'note': note});
  Future<void> acceptOffer(String id, String offerId) =>
    http.post('${_deal(id)}/settlement/accept', body: {'offer_id': offerId});
  Future<void> withdrawOffer(String id) => http.post('${_deal(id)}/settlement/withdraw');

  // ---- the arbiter
  Future<void> nameArbiter(String id, String userId) =>
    http.post('${_deal(id)}/arbiter', body: {'arbiter_id': userId});
  Future<void> drawArbiters(String id) => http.post('${_deal(id)}/arbiter/draw');
  Future<void> strikeArbiter(String id, String userId) =>
    http.post('${_deal(id)}/arbiter/strike', body: {'candidate_id': userId});
  Future<void> answerArbiter(String id, {required bool accept}) =>
    http.post('${_deal(id)}/arbiter/respond', body: {'accept': accept});

  /// [outcome]: pay_seller, refund_buyer or split (with [buyerBps]).
  Future<void> decide(String id, String outcome, {int? buyerBps}) => http.post('${_deal(id)}/arbiter/decide',
    body: {'outcome': outcome, if (outcome == 'split') 'buyer_bps': buyerBps});

  Future<List<MediatorCase>> mediatorCases() async =>
    [for (final c in objList(await http.get('$_v/disputes/mine'))) MediatorCase(c)];
  Future<void> resolve(String disputeId, int buyerBps, String reason) =>
    http.post('$_v/disputes/${_e(disputeId)}/resolve',
      body: {'buyer_bps': buyerBps, 'seller_bps': 10000 - buyerBps, 'reason': reason});
}
