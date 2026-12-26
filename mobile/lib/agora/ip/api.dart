/// `/v1/seal`, `/v1/ipregistry`, `/v1/cleantitle`, `/v1/ledger` (routes in services/agora/modules/*/router.py),
/// plus the few lookups the pickers need. Request shapes are checked against the web's openapi.json in
/// test/agora/ip_api_test.dart.
library;

import 'package:flutter/widgets.dart';

import '../api/json_http.dart';
import '../services.dart';

IpApi ipApi(BuildContext context) => IpApi(AgoraScope.of(context).agora.http);

String _e(String v) => Uri.encodeComponent(v);

/// A person who can be named.
typedef Person = ({String id, String name});

class IpApi {
  IpApi(this.http);
  final JsonHttp http;

  Future<Json> _get(String path, [Map<String, Object?>? query]) async => obj(await http.get('/v1$path', query: query));
  Future<List<Json>> _list(String path, [Map<String, Object?>? query]) async => objList(await http.get('/v1$path', query: query));
  Future<Json> _post(String path, [Object? body]) async => obj(await http.post('/v1$path', body: body));

  // ---- pickers --------------------------------------------------------------------------------------------------
  Future<Person> me() async {
    final j = await _get('/account/me');
    return (id: str(j['user_id']), name: str(j['display_name'], 'You'));
  }

  Future<List<({String id, String name})>> groups() async =>
    [for (final g in await _list('/groups')) (id: str(g['id']), name: str(g['name']))];

  /// Connections and, with [groupId], that group's members, by name.
  Future<List<Person>> people({String? groupId}) async {
    final rows = [
      ...await _list('/requests/connections', {'detail': true}),
      if (groupId != null) ...await _list('/groups/${_e(groupId)}/members'),
    ];
    final all = {for (final r in rows) str(r['user_id']): str(r['display_name'], 'Unnamed member')};
    return [for (final e in all.entries) (id: e.key, name: e.value.isEmpty ? 'Unnamed member' : e.value)]
      ..sort((a, b) => a.name.toLowerCase().compareTo(b.name.toLowerCase()));
  }

  // ---- seals ----------------------------------------------------------------------------------------------------
  Future<List<Json>> mySeals() => _list('/seal/mine');
  Future<List<Json>> sharedSeals() => _list('/seal/shared');
  Future<Json> seal(String id) => _get('/seal/${_e(id)}');
  Future<List<String>> sealKeys() async => [for (final k in objList((await _get('/seal/keys'))['keys'])) str(k['public_key'])];
  Future<Json> createHashSeal(Json body) => _post('/seal/hash', body);
  Future<Json> createStoredSeal(Json body) => _post('/seal/payload', body);
  Future<Json> approveSeal(String id) => _post('/seal/${_e(id)}/approve');
  Future<Json> takeBackApproval(String id) async => obj(await http.delete('/v1/seal/${_e(id)}/approve'));
  Future<Json> replaceApprover(String id, String oldId, String newId) =>
    _post('/seal/${_e(id)}/approvers/replace', {'old_user_id': oldId, 'new_user_id': newId});
  Future<Json> checkIn(String id) => _post('/seal/${_e(id)}/check-in');
  Future<void> eraseSeal(String id) => http.delete('/v1/seal/${_e(id)}');
  Future<Json> sealProof(String id) => _get('/seal/${_e(id)}/proof');
  Future<Json> sealContent(String id) => _get('/seal/${_e(id)}/payload');

  // ---- IP registry: records -------------------------------------------------------------------------------------
  Future<Json> ipSettings() => _get('/ipregistry/settings');
  Future<List<Json>> records() async => objList((await _get('/ipregistry/records'))['records']);
  Future<List<Json>> sharedRecords() async => objList((await _get('/ipregistry/records/shared'))['records']);
  Future<List<Json>> publicRecords({String q = '', String? kind, int offset = 0, int limit = 20}) async =>
    objList((await _get('/ipregistry/public', {'q': q.isEmpty ? null : q, 'kind': kind, 'limit': limit, 'offset': offset}))['records']);
  Future<Json> record(String id) => _get('/ipregistry/records/${_e(id)}');
  Future<Json> createRecord(Json body) => _post('/ipregistry/records', body);
  Future<Json> editRecord(String id, Json body) async => obj(await http.patch('/v1/ipregistry/records/${_e(id)}', body: body));
  Future<void> deleteRecord(String id) => http.delete('/v1/ipregistry/records/${_e(id)}');
  Future<Json> addRecordVersion(String id, String sha256, String note) =>
    _post('/ipregistry/records/${_e(id)}/versions', {'sha256': sha256, 'note': note});
  Future<Json> confirmRecord(String id) => _post('/ipregistry/records/${_e(id)}/confirm');
  Future<void> leaveRecord(String id) => http.post('/v1/ipregistry/records/${_e(id)}/leave');
  Future<Json> setRecordVisibility(String id, Json body) async =>
    obj(await http.patch('/v1/ipregistry/records/${_e(id)}/visibility', body: body));
  Future<Json> exportRecord(String id) => _get('/ipregistry/records/${_e(id)}/export');

  // ---- IP registry: titles --------------------------------------------------------------------------------------
  Future<Json> licences() async => obj((await _get('/ipregistry/licences'))['licences']);
  Future<List<Json>> myTitles() async => objList((await _get('/ipregistry/titles'))['titles']);
  Future<List<Json>> publicTitles({String q = '', String? kind, int offset = 0, int limit = 20}) async =>
    objList((await _get('/ipregistry/titles/public', {'q': q.isEmpty ? null : q, 'kind': kind, 'limit': limit, 'offset': offset}))['titles']);
  Future<Json> title(String id) => _get('/ipregistry/titles/${_e(id)}');
  Future<Json> createTitle(Json body) => _post('/ipregistry/titles', body);
  Future<Json> editTitle(String id, Json body) async => obj(await http.patch('/v1/ipregistry/titles/${_e(id)}', body: body));
  Future<void> deleteTitle(String id) => http.delete('/v1/ipregistry/titles/${_e(id)}');
  Future<Json> addTitleVersion(String id, String sha256, String note) =>
    _post('/ipregistry/titles/${_e(id)}/versions', {'sha256': sha256, 'note': note});
  Future<Json> cosign(String id) => _post('/ipregistry/titles/${_e(id)}/cosign');
  Future<void> leaveTitle(String id) => http.post('/v1/ipregistry/titles/${_e(id)}/leave');
  Future<Json> dispute(String id, String statement) => _post('/ipregistry/titles/${_e(id)}/dispute', {'statement': statement});
  Future<Json> withdrawDispute(String id) => _post('/ipregistry/titles/${_e(id)}/dispute/withdraw');
  Future<void> object(String id, String statement) =>
    http.post('/v1/ipregistry/titles/${_e(id)}/objections', body: {'statement': statement});
  Future<Json> addSource(String id, Json body) => _post('/ipregistry/titles/${_e(id)}/derived-from', body);
  Future<void> removeSource(String id, String edge) => http.delete('/v1/ipregistry/titles/${_e(id)}/derived-from/${_e(edge)}');
  Future<Json> setTerms(String id, Json body) => _post('/ipregistry/titles/${_e(id)}/terms', body);
  Future<Json> trail(String id) => _get('/ipregistry/items/${_e(id)}/trail');
  Future<Json> exportTrail(String id) => _get('/ipregistry/items/${_e(id)}/trail/export');
  Future<Json> transfer(String id, String to, int shareBps, String note) =>
    _post('/ipregistry/titles/${_e(id)}/transfers', {'to_user_id': to, 'share_bps': shareBps, 'note': note});
  Future<Json> proposeOwners(String id, List<Json> owners, List<String> contributorIds) =>
    _post('/ipregistry/titles/${_e(id)}/owners', {'owners': owners, 'contributor_ids': contributorIds});
  Future<List<Json>> titleChanges(String id) async => objList((await _get('/ipregistry/titles/${_e(id)}/changes'))['changes']);
  Future<List<Json>> myChanges() async => objList((await _get('/ipregistry/changes'))['changes']);
  /// [acknowledgeDisclosure]: the member ticked the patent note; needed to agree to make a title public.
  Future<Json> agreeChange(String id, {bool acknowledgeDisclosure = false}) => _post('/ipregistry/changes/${_e(id)}/agree',
    acknowledgeDisclosure ? {'acknowledge_disclosure': true} : null);
  Future<Json> refuseChange(String id) => _post('/ipregistry/changes/${_e(id)}/refuse');

  // ---- Clean Title ----------------------------------------------------------------------------------------------
  Future<Json> check(Json body) => _post('/cleantitle/check', body);
  Future<List<Json>> reports() async => objList((await _get('/cleantitle/reports'))['reports']);
  Future<Json> report(String id) => _get('/cleantitle/reports/${_e(id)}');
  Future<void> deleteReport(String id) => http.delete('/v1/cleantitle/reports/${_e(id)}');

  // ---- ledger ---------------------------------------------------------------------------------------------------
  static String _g(String id) => '/ledger/groups/${_e(id)}';
  static String _a(String id) => '/ledger/agreements/${_e(id)}';

  Future<List<Json>> contributions(String groupId, {String? subjectId}) =>
    _list('${_g(groupId)}/contributions', {'subject_id': subjectId, 'order': 'newest'});
  Future<List<Json>> subjects(String groupId) => _list('${_g(groupId)}/subjects');
  Future<Json> logWork(Json body) => _post('/ledger/contributions', body);
  Future<Json> review(String id, String verdict, [String note = '']) =>
    _post('/ledger/contributions/${_e(id)}/review', {'verdict': verdict, 'note': note});
  Future<Json> retract(String id, [String note = '']) => _post('/ledger/contributions/${_e(id)}/retract', {'note': note});
  Future<Json> credit(String groupId, String subjectId) => _get('${_g(groupId)}/credit', {'subject_id': subjectId});
  Future<Json> creditFile(String groupId, String subjectId, String format) =>
    _get('${_g(groupId)}/credit-export', {'subject_id': subjectId, 'format': format});
  Future<Json> creditMapping(String groupId) => _get('${_g(groupId)}/credit-mapping');
  Future<Json> setCreditMapping(String groupId, String kind, List<String> roles) async =>
    obj(await http.put('/v1${_g(groupId)}/credit-mapping/${_e(kind)}', body: {'roles': roles}));
  Future<Json> agreementTemplate() => _get('/ledger/agreements/template');
  Future<List<Json>> agreements(String groupId) => _list('${_g(groupId)}/agreements');
  Future<List<Json>> signedAgreements() => _list('/ledger/agreements/signed');
  Future<Json> agreement(String id) => _get(_a(id));
  Future<Json> createAgreement(String groupId, String title) => _post('/ledger/agreements', {'group_id': groupId, 'title': title});
  Future<Json> editAgreement(String id, Json body) async => obj(await http.patch('/v1${_a(id)}', body: body));
  Future<Json> diff(String id, int from, int to) => _get('${_a(id)}/diff', {'old': from, 'new': to});
  Future<Json> agreementDocument(String id, int version) => _get('${_a(id)}/versions/$version/document');
  Future<Json> propose(String id) => _post('${_a(id)}/propose');
  Future<Json> sign(String id, int version, String contentSha256) =>
    _post('${_a(id)}/sign', {'version': version, 'content_sha256': contentSha256});
  Future<Json> withdrawAgreement(String id, String reason) => _post('${_a(id)}/withdraw', {'reason': reason});
  Future<Json> amend(String id, String changeNote) => _post('${_a(id)}/amend', {'change_note': changeNote});
  Future<Json> endAgreement(String id, String reason) => _post('${_a(id)}/end', {'reason': reason});
}
