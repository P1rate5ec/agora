/// Look Then Pay (`services/agora/modules/lookthenpay/router.py`).
///
/// Asking for a file, paying, listing a new file and handing a file over stay on the Agora website; everything else a
/// buyer or a seller does is here.
library;

import 'dart:typed_data';

import '../api/json_http.dart';

const _v = '/v1/lookthenpay';
String _e(String s) => Uri.encodeComponent(s);

/// One thing a machine checks before the seller is paid.
extension type Claim(Json j) {
  String get id => str(j['id']);
  String get text => str(j['text'], str(j['kind']).replaceAll('_', ' '));
}

extension type Listing(Json j) {
  String get id => str(j['id']);
  String get sellerId => str(j['seller_id']);
  String get title => str(j['title'], 'File');
  Json get about => obj(j['descriptor']);
  String get description => str(about['description']);
  String get kind => str(about['kind'], 'dataset');
  String get licence => str(about['licence']);
  String get fileName => str(about['file_name']);
  int get fileSize => integer(about['file_size']);
  List<Claim> get claims => [for (final c in objList(j['assertions'])) Claim(c)];
  int get price => integer(j['price_minor']);
  String get currency => str(j['currency'], 'USD');
  bool get listed => j['state'] == 'listed';
  bool get mine => boolean(j['mine']);
  String? get myPurchaseId => strOrNull(j['my_purchase_id']);
  DateTime? get createdAt => date(j['created_at']);
}

extension type Purchase(Json j) {
  String get id => str(j['id']);
  String get listingId => str(j['listing_id']);
  String get buyerId => str(j['buyer_id']);
  String get sellerId => str(j['seller_id']);
  bool get buying => j['role'] != 'seller';
  String get otherId => buying ? sellerId : buyerId;
  String get state => str(j['state']);
  String? get dealId => strOrNull(j['deal_id']);
  Map<String, bool> get results =>
    {for (final e in obj(j['results']).entries) if (e.value is bool) e.key: e.value as bool};
  String get title => str(j['title'], 'File');
  Json get about => obj(j['descriptor']);
  String get fileName => str(about['file_name']);
  int get fileSize => integer(about['file_size']);
  String get licence => str(about['licence']);
  List<Claim> get claims => [for (final c in objList(j['assertions'])) Claim(c)];
  String get sha256 => str(j['artifact_sha256']);
  int get price => integer(j['price_minor']);
  String get currency => str(j['currency'], 'USD');

  /// Where the money is: none, waiting, held, sending, paid_out, refunded, disputed, stopped.
  String get money => str(j['money'], 'none');

  /// hand_over, wait_for_file, pay, wait_for_payment, check, wait_for_decision, retry, download or done.
  String get next => str(j['next'], 'done');
  bool get canStop => boolean(j['can_stop']);
  int get packageSize => integer(obj(j['package'])['size']);
  List<(String, DateTime?)> get history =>
    [for (final h in objList(j['history'])) (str(h['step']), date(h['at']))];
  bool get downloaded => history.any((h) => h.$1 == 'downloaded');
  DateTime? get expiresAt => date(j['expires_at']);
}

class LookThenPayApi {
  LookThenPayApi(this.http);

  final JsonHttp http;

  static String _listing(String id) => '$_v/listings/${_e(id)}';
  static String _purchase(String id) => '$_v/purchases/${_e(id)}';

  static (List<T>, String?) _page<T>(Object? answer, T Function(Json) read) =>
    ([for (final x in objList(obj(answer)['items'])) read(x)], strOrNull(obj(answer)['next_cursor']));

  Future<(List<Listing>, String?)> listings({String q = '', String kind = '', bool mine = false, String sort = 'new',
      String? cursor}) async =>
    _page(await http.get('$_v/listings', query: {'q': q.isEmpty ? null : q, 'kind': kind.isEmpty ? null : kind,
      'mine': mine ? true : null, 'sort': sort, 'cursor': cursor}), Listing.new);
  Future<Listing> listing(String id) async => Listing(obj(await http.get(_listing(id))));

  /// Title, words and price only; the file and its claims change on the website. The whole descriptor is sent back,
  /// because the server replaces it.
  Future<void> edit(Listing l, {required String title, required String description, required String licence,
      required int price}) =>
    http.patch(_listing(l.id), body: {'title': title, 'price_minor': price,
      'descriptor': {...l.about, 'description': description, 'licence': licence}});
  Future<void> withdraw(String id) => http.post('${_listing(id)}/withdraw');
  Future<void> relist(String id) => http.post('${_listing(id)}/relist');
  Future<void> remove(String id) => http.delete(_listing(id));
  Future<void> report(String id, String reason, String details) =>
    http.post('${_listing(id)}/report', body: {'reason': reason, 'details': details});

  Future<(List<Purchase>, String?)> purchases({required String role, String? listingId, String? cursor}) async =>
    _page(await http.get('$_v/purchases', query: {'role': role, 'listing_id': listingId, 'cursor': cursor}),
      Purchase.new);
  Future<Purchase> purchase(String id) async => Purchase(obj(await http.get(_purchase(id))));

  /// Checks every claim: the seller is paid if all pass, the buyer gets the money back if one fails.
  Future<void> check(String id) => http.post('${_purchase(id)}/check');
  Future<void> stop(String id) => http.post('${_purchase(id)}/abandon');
  Future<String> key(String id) async => str(obj(await http.get('${_purchase(id)}/key'))['key_b64']);

  /// The encrypted file exactly as it was checked (opened on this phone: lookthenpay_open.dart).
  Future<Uint8List> file(String id) => http.bytes('${_purchase(id)}/file');

  /// The file opened on this phone and is the one that was checked.
  Future<void> received(String id) => http.post('${_purchase(id)}/received');
}
