/// Wallets, statements, split plans and shares (`services/agora/modules/payments`: router.py, plan_routes.py).
///
/// Only what a phone may do: nothing here starts, funds or completes a payment. Top-ups and paying a share are done on
/// the Agora website (store rules), so those routes are left out on purpose; see test/agora/money/every_screen_test.dart.
library;

import '../api/json_http.dart';

const _v = '/v1/payments';
String _e(String s) => Uri.encodeComponent(s);

extension type Wallet(Json j) {
  String get id => str(j['wallet_id']);
  int get balance => integer(j['balance_minor']);
  String get currency => str(j['currency'], 'USD');
  String get notice => str(j['notice']);
  int get lowThreshold => integer(j['low_threshold_minor']);
  int get graceDays => integer(j['grace_days']);
  DateTime? get lowSince => date(j['low_since']);
}

extension type GroupWallets(Json j) {
  String get groupId => str(j['group_id']);
  String get groupName => str(j['group_name'], 'Group');
  bool get archived => boolean(j['archived']);
  bool get canManage => boolean(j['can_manage']);
  bool get needsVote => boolean(j['changes_need_vote']);
  List<Wallet> get wallets => [for (final w in objList(j['wallets'])) Wallet(w)];
}

/// What this server says about its payments (practice, test, paused).
extension type PayConfig(Json j) {
  bool get paused => boolean(j['paused']);
  String get modeText => str(j['mode_text']);
}

extension type StatementEntry(Json j) {
  String get id => str(j['entry_id']);
  String get kind => str(j['kind']);
  int get amount => integer(j['amount_minor']);
  int get balanceAfter => integer(j['balance_after_minor']);
  String get currency => str(j['currency'], 'USD');
  String get memo => str(j['memo']);
  DateTime? get createdAt => date(j['created_at']);
}

extension type StatementPage(Json j) {
  List<StatementEntry> get entries => [for (final e in objList(j['entries'])) StatementEntry(e)];
  String? get next => strOrNull(j['next_cursor']);
  int get count => integer(j['count']);
  int get inMinor => integer(j['in_minor']);
  int get outMinor => integer(j['out_minor']);
}

/// Which movements to show; days are UTC (as in the CSV file of the website).
class StatementFilter {
  const StatementFilter({this.direction, this.kind, this.since, this.until});

  final String? direction;
  final String? kind;
  final String? since;
  final String? until;

  bool get isEmpty => direction == null && kind == null && since == null && until == null;
}

extension type Topup(Json j) {
  String get id => str(j['checkout_id']);
  int get amount => integer(j['amount_minor']);
  String get currency => str(j['currency'], 'USD');
  String get method => str(j['method'], 'card');
  String get state => str(j['state']);
  int get refunded => integer(j['refunded_minor']);
  bool get mine => boolean(j['mine']);
  bool get simulated => boolean(j['simulated']);
  DateTime? get createdAt => date(j['created_at']);
}

/// One month's part of a split plan.
extension type Share(Json j) {
  String get id => str(j['contribution_id']);
  String get groupId => str(j['group_id']);
  String get groupName => str(j['group_name']);
  String get planName => str(j['plan_name'], 'Split plan');
  String get period => str(j['period']);
  String get userId => str(j['user_id']);
  int get amount => integer(j['amount_minor']);
  String get currency => str(j['currency'], 'USD');
  String get status => str(j['status']);
  String? get paidBy => strOrNull(j['paid_by']);
  bool get poolRequested => boolean(j['pool_requested']);
}

extension type SplitPlan(Json j) {
  String get id => str(j['plan_id']);
  String get name => str(j['name'], 'Split plan');
  String get mode => str(j['mode']);
  int get monthly => integer(j['monthly_amount_minor']);
  String get currency => str(j['currency'], 'USD');
  String get status => str(j['status']);
  Map<String, int> get amounts => {for (final e in obj(j['amounts']).entries) e.key: integer(e.value)};
  int get uncovered => integer(j['uncovered_minor']);
  List<String> get leftMembers => strList(j['left_member_ids']);
  String? get nextCharge => strOrNull(j['next_charge_date']);
}

class PaymentsApi {
  PaymentsApi(this.http);

  final JsonHttp http;

  Future<PayConfig> config() async => PayConfig(obj(await http.get('$_v/config')));

  Future<List<Wallet>> myWallets() async =>
    [for (final w in objList(await http.get('$_v/me/wallets'))) Wallet(w)];

  Future<GroupWallets> groupWallets(String groupId) async =>
    GroupWallets(obj(await http.get('$_v/groups/${_e(groupId)}/wallets')));

  Future<Wallet> pool() async => Wallet(obj(await http.get('$_v/pool')));

  Future<StatementPage> statement(String walletId, {StatementFilter filter = const StatementFilter(),
      String? cursor, int limit = 25}) async =>
    StatementPage(obj(await http.get('$_v/wallets/${_e(walletId)}/statement', query: {
      'kind': filter.kind, 'direction': filter.direction, 'since': filter.since, 'until': filter.until,
      'cursor': cursor, 'limit': limit})));

  Future<List<Topup>> topups(String walletId) async =>
    [for (final t in objList(await http.get('$_v/wallets/${_e(walletId)}/topups'))) Topup(t)];

  /// My own open shares, in every group.
  Future<List<Share>> myShares() async =>
    [for (final s in objList(await http.get('$_v/me/contributions'))) Share(s)];

  Future<List<Share>> groupShares(String groupId) async =>
    [for (final s in objList(await http.get('$_v/groups/${_e(groupId)}/contributions'))) Share(s)];

  Future<List<SplitPlan>> plans(String groupId) async =>
    [for (final p in objList(await http.get('$_v/groups/${_e(groupId)}/plans'))) SplitPlan(p)];

  // ---- group admins (none of these pays anything)

  Future<void> waive(String shareId) => http.post('$_v/contributions/${_e(shareId)}/waive');

  /// Asks Agora staff to cover the share from the shared pool. Staff decide.
  Future<void> askPool(String shareId) => http.post('$_v/contributions/${_e(shareId)}/cover-from-pool');

  /// Pauses or resumes. True when the group votes on it first.
  Future<bool> setPlanActive(String planId, {required bool active}) async =>
    _proposed(await http.patch('$_v/plans/${_e(planId)}', body: {'active': active}));

  /// Ends the plan for good. True when the group votes on it first.
  Future<bool> cancelPlan(String planId) async => _proposed(await http.delete('$_v/plans/${_e(planId)}'));

  static bool _proposed(Object? answer) => obj(answer)['status'] == 'proposed';
}
