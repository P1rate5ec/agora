/// A server that has something to show on every Seals, IP registry, Clean Title and ledger screen, and fake files.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:zulip/agora/ip/files.dart';

import 'fake_http.dart';

const when = '2026-12-20T10:00:00+00:00';
const sha = 'a18705787d8716cf0c21de23718aed20ade183d7e0b74c2282c1652278923929';
const warning = 'Making something public can end the chance of a patent on it, in many countries at once and for good.';
const soil = 'soil core protocol\n';

class FakeFiles extends IpFiles {
  FakeFiles([Map<String, List<int>>? files]) : queue = [for (final e in (files ?? {'soil.txt': utf8.encode(soil)}).entries)
    PickedFile.bytes(e.key, Uint8List.fromList(e.value))];

  /// What the member picks, in order; the last one again after that.
  final List<PickedFile> queue;
  final List<(String, List<int>)> shared = [];
  bool shareWorks = true;

  @override
  Future<PickedFile?> pick() async => queue.length > 1 ? queue.removeAt(0) : queue.firstOrNull;

  @override
  Future<bool> share(String name, List<int> bytes, {String mimeType = 'application/json'}) async {
    shared.add((name, bytes));
    return shareWorks;
  }
}

Map<String, Object?> person(String id, String name, {String? approvedAt, bool gone = false}) =>
  {'user_id': id, 'name': name, 'gone': gone, 'approved_at': approvedAt};

Map<String, Object?> seal({String id = 's1', bool owner = true, bool released = false, bool approve = false,
    bool stored = true, String type = 'all_of', Map<String, Object?> more = const {}}) => {
  'seal_id': id, 'owner_id': owner ? 'u1' : 'u2', 'owner_name': owner ? 'Ada' : 'Bob Reyes', 'is_owner': owner,
  'kind': 'document', 'title': 'Soil protocol', 'sha256': sha, 'meta': {'note': 'First draft'}, 'created_at': when,
  'commit_alg': 'hmac-sha256-salted/v1', 'origin': 'member',
  'release_policy': {'type': type, 'approvers': ['u2'], 'k': 1, 'not_before': null, 'inactive_days': 90},
  'released': released, 'released_at': released ? when : null, 'has_ciphertext': stored,
  'timestamp': {'at': when, 'methods': {'local_chain': 'complete'}},
  'approvers': type == 'inactivity' ? <Object?>[] : [person('u2', 'Bob Reyes'), person('u3', 'Carol', gone: true)],
  'recipients': [person('u5', 'Dana Kim')], 'my_approval': null, 'can_approve': approve,
  'can_open': stored && (owner || released), 'opens_after': type == 'inactivity' ? '2027-03-01T00:00:00+00:00' : null,
  'code_kept': owner, ...more};

Map<String, Object?> contributor(String? id, String name, String state) =>
  {'user_id': id, 'name': name, 'display_name': name, 'state': state, 'roles': ['data'], 'ledger_contribution_ids': <Object>[]};

Map<String, Object?> record({bool owner = true, bool answer = false, Map<String, Object?> more = const {}}) => {
  'id': 'r1', 'owner_id': owner ? 'u1' : 'u2', 'owner_name': owner ? 'Ada' : 'Bob Reyes', 'kind': 'dataset',
  'title': 'Soil moisture readings from the long field experiment', 'description': 'Weekly readings.', 'sha256': sha,
  'timestamp': {'at': when, 'methods': {'local_chain': 'complete'}}, 'license': 'CC-BY-4.0', 'license_text': null,
  'contributors': [contributor('u1', 'Ada', 'confirmed'), contributor('u2', 'Bob Reyes', 'waiting')],
  'waiting_contributors': 1, 'visibility': 'private', 'group_id': null, 'patent_safe': true, 'version': 2,
  'created_at': when, 'statement': 'It is not a patent and not legal advice.', 'is_owner': owner,
  'my_answer_needed': answer, 'can_export': true,
  'versions': [{'version': 1, 'at': when, 'note': ''}, {'version': 2, 'at': when, 'note': 'Cleaned'}],
  'ledger_contributions': [{'id': 'c1', 'kind': 'data', 'description': 'Collected cores', 'date': '2026-12-01',
    'user_id': 'u1', 'status': 'confirmed'}], ...more};

Map<String, Object?> title({bool owner = true, bool answer = false, bool party = true, String status = 'asserted',
    Map<String, Object?> more = const {}}) => {
  'id': 't1', 'item_kind': 'dataset', 'title': 'Calibrated soil sensor data', 'sha256': sha, 'visibility': 'private',
  'group_id': null, 'created_by': owner ? 'u1' : 'u2', 'created_by_name': owner ? 'Ada' : 'Bob Reyes',
  'owners': [{'user_id': 'u1', 'name': '', 'display_name': 'Ada', 'share_bps': 6000, 'basis': 'built it', 'state': 'confirmed'},
    {'user_id': null, 'name': 'Field station', 'display_name': 'Field station', 'share_bps': 4000, 'basis': '', 'state': 'named'}],
  'ownership_basis': 'Collected on station land.', 'contributor_ids': ['u2'], 'status': status, 'cosigned_by': ['u1'],
  'awaiting_cosign': ['u2'], 'awaiting_count': 1,
  'derived_from': [{'id': 'e1', 'parent_title_id': null, 'parent': null, 'external': {'name': 'Weather archive',
    'url': 'https://example.org/weather', 'kind': 'dataset'}, 'licence': 'CC-BY-4.0', 'evidence': <Object>[],
    'has_consent_record': true}],
  'terms': {'id': 'm1', 'version': 1, 'licence_key': 'CC-BY-4.0', 'licence_name': 'Creative Commons Attribution',
    'summary': 'Others may use it if they name you.', 'text': 'Full text.', 'custom_text': null,
    'properties': <String, Object?>{}},
  'version': 1, 'versions': [{'version': 1, 'at': when, 'note': ''}], 'created_at': when,
  'statement': 'Agora records claims; it does not decide ownership.', 'people': {'u1': 'Ada', 'u2': 'Bob Reyes'},
  'is_party': party, 'is_owner': owner && party, 'is_creator': owner, 'my_answer_needed': answer, 'i_am_listed': party,
  'i_object': false, 'patent_safe': false, ...more};

Map<String, Object?> change({String kind = 'transfer', bool answer = true, String proposedBy = 'u2'}) => {'id': 'ch1',
  'title_id': 't1', 'kind': kind, 'proposed_by': proposedBy, 'status': 'open',
  'payload': kind == 'transfer' ? {'to_user_id': 'u1', 'share_bps': 1000, 'note': 'for the code'} : <String, Object?>{},
  'needed': ['u1'], 'agreed': <Object>[], 'created_at': when, 'my_answer_needed': answer,
  'people': {'u1': 'Ada', 'u2': 'Bob Reyes'}, 'item': title()};

Map<String, Object?> report({bool stale = false, String? dealId, bool mine = true}) => {'report_id': 'p1', 'item_id': 't1',
  'item_title': 'Calibrated soil sensor data', 'item_kind': 'dataset', 'status': 'conflicts',
  'summary': '1 conflict with your plan', 'checked_at': when,
  'intended_use': {'purpose': 'commercial', 'field': 'farming', 'on': '2026-12-20', 'derivative': true},
  'findings': [{'code': 'nc', 'severity': 'conflict', 'message': 'A source may not be used commercially.',
    'next_step': 'Ask its owner for other terms.', 'depth': 1,
    'upstream': {'title': 'Weather archive', 'item_kind': 'dataset', 'licence': 'CC-BY-NC-4.0'},
    'links': [{'label': 'Open the source', 'url': 'https://example.org/weather'}]}],
  'upstream': [{'title': 'Weather archive', 'item_kind': 'dataset', 'licence': 'CC-BY-NC-4.0', 'depth': 1}],
  'statement': 'Not legal advice.', 'out_of_date': stale, 'out_of_date_reasons': stale ? ['The sources changed.'] : <String>[],
  'mine': mine, 'can_open_item': true, 'deal_id': dealId, 'report_sha256': sha};

Map<String, Object?> entry(String id, {bool mine = false, String status = 'unconfirmed'}) => {'id': id,
  'group_id': 'g1', 'subject_id': 'Soil paper', 'user_id': mine ? 'u1' : 'u2', 'name': mine ? 'Ada' : 'Bob Reyes',
  'kind': 'code', 'description': mine ? 'Wrote the calibration script' : 'Ran the field samples', 'links':
    ['https://example.org/commit/1'], 'hashes': <String>[], 'credit_roles': <String>[], 'date': '2026-12-01',
  'corrects_id': null, 'corrected_by': null, 'retracted': false, 'status': status, 'mine': mine, 'my_verdict': null,
  'reviews': status == 'disputed' ? [{'user_id': 'u1', 'name': 'Ada', 'verdict': 'dispute', 'note': 'Not in March.'}]
    : <Object>[]};

Map<String, Object?> agreement({bool myTurn = true, String status = 'proposed', int versions = 2}) => {'id': 'a1',
  'group_id': 'g1', 'title': 'Our soil paper together', 'status': status, 'current_version': versions,
  'active_version': versions > 1 ? 1 : null, 'disclaimer': 'A template, not legal advice.', 'end_reason': '',
  'versions': [
    for (var i = 1; i <= versions; i++) {'version': i, 'status': i < versions ? 'active' : status,
      'sections': {'goals': 'Measure soil moisture $i.', 'x_Money': 'No money.'}, 'authorship_order': ['u1', 'u2'],
      'parties': ['u1', 'u2'], 'signed_by': i < versions ? ['u1', 'u2'] : ['u2'],
      'signatures': [{'user_id': 'u2', 'signed_at': when}], 'change_note': i > 1 ? 'Clearer goals' : '',
      'content_sha256': sha, 'seal_id': i < versions ? 's9' : null, 'returned': null}],
  'people': {'u1': 'Ada', 'u2': 'Bob Reyes'}, 'my_turn': myTurn, 'can_end': true, 'former_member': false,
  'membership_changes': {'joined': <String>[], 'left': <String>[]}};

const template = {'sections': {'goals': 'What we want to find out.'}, 'labels': {'goals': 'Goals'}, 'order': ['goals'],
  'disclaimer': 'A template.', 'max_section_length': 4000, 'max_extra_sections': 6};

const settings = {'titles_enabled': true, 'kinds': ['idea', 'dataset', 'code', 'result'], 'licenses': {
  'CC-BY-4.0': 'Creative Commons Attribution 4.0', 'MIT': 'MIT License', 'custom': 'Custom terms'},
  'disclosure_warning': warning, 'statement': 'It is not a patent and not legal advice.'};

const licences = {'licences': {'CC-BY-4.0': {'name': 'Creative Commons Attribution', 'commercial': true,
  'derivatives': true, 'summary': 'Others may use it if they name you.'}, 'custom': {'name': 'Own terms', 'summary': ''}}};

const ipModuleNames = ['seal', 'ipregistry', 'cleantitle', 'ledger'];

/// A server that keeps its answers until [open] is called.
class HeldBackend extends FakeBackend {
  final _gate = Completer<void>();
  String? holding;
  void open() => _gate.complete();

  @override
  // ignore: overridden_fields
  late final MockClient client = MockClient((req) async {
    requests.add(req);
    final key = '${req.method} ${req.url.path}';
    if (key == holding) {
      await _gate.future;
      return http.Response('{}', 503);
    }
    final handler = routes[key];
    return handler == null ? http.Response('{}', 404)
      : http.Response(jsonEncode(handler(req)), 200, headers: {'content-type': 'application/json'});
  });
}

FakeBackend ipServer({FakeBackend? into,List<String> modules = ipModuleNames, bool empty = false}) {
  final fake = into ?? FakeBackend();
  void on(String path, Object? body) => fake.on('GET /v1$path', body);
  List<Object?> some(List<Object?> rows) => empty ? const [] : rows;
  on('/features', {'modules': {for (final m in modules) m: 'alpha'}});
  on('/account/me', {'user_id': 'u1', 'display_name': 'Ada', 'age_checked': true});
  on('/groups', some([{'id': 'g1', 'name': 'Soil lab'}]));
  on('/groups/g1/members', [{'user_id': 'u2', 'display_name': 'Bob Reyes'}]);
  on('/requests/connections', some([{'user_id': 'u2', 'display_name': 'Bob Reyes'}, {'user_id': 'u3', 'display_name': 'Carol'}]));
  on('/seal/mine', some([seal(), seal(id: 's2', released: true)]));
  on('/seal/shared', some([seal(id: 's3', owner: false, approve: true)]));
  on('/seal/s1', seal());
  on('/seal/s3', seal(id: 's3', owner: false, approve: true));
  on('/seal/keys', {'keys': <Object>[]});
  on('/ipregistry/settings', settings);
  on('/ipregistry/records', {'records': some([record()])});
  on('/ipregistry/records/shared', {'records': some([record(owner: false, answer: true)])});
  on('/ipregistry/public', {'records': some([record(owner: false)])});
  on('/ipregistry/records/r1', record());
  on('/ipregistry/licences', licences);
  on('/ipregistry/titles', {'titles': some([title()])});
  on('/ipregistry/titles/public', {'titles': some([{...title(owner: false, party: false), 'id': 't2'}])});
  on('/ipregistry/titles/t1', title());
  on('/ipregistry/titles/t1/changes', {'changes': some([change()])});
  on('/ipregistry/changes', {'changes': some([change()])});
  for (final id in ['r1', 't1']) {
    on('/ipregistry/items/$id/trail', {'trail': [{'at': when, 'source': 'ipregistry', 'kind': 'created', 'actor_id': 'u1',
      'ref': <String, Object?>{}}], 'people': {'u1': 'Ada'}});
  }
  on('/cleantitle/reports', {'reports': some([report()])});
  on('/cleantitle/reports/p1', report());
  on('/ledger/agreements/signed', <Object>[]);
  on('/ledger/agreements/template', template);
  on('/ledger/agreements/a1', agreement());
  on('/ledger/groups/g1/agreements', some([agreement()]));
  on('/ledger/groups/g1/subjects', some([{'subject_id': 'Soil paper', 'label': 'Soil paper', 'entries': 3,
    'unconfirmed': 1, 'disputed': 1, 'last_date': '2026-12-01'}]));
  on('/ledger/groups/g1/contributions', some([entry('c1'), entry('c2', mine: true, status: 'disputed')]));
  on('/ledger/groups/g1/credit', {'subject_id': 'Soil paper', 'confirmed': 1, 'unconfirmed': 1, 'disputed': 1,
    'statement': 'Bob Reyes: Investigation.', 'authors': [{'user_id': 'u2', 'name': 'Bob Reyes', 'roles': ['Investigation']}]});
  on('/ledger/groups/g1/credit-mapping', {'roles': ['Software', 'Investigation'], 'mapping': {'code': ['Software']},
    'can_edit': true});
  on('/ledger/agreements/a1/diff', {'from': 1, 'to': 2, 'changed': true, 'people': {'u1': 'Ada', 'u2': 'Bob Reyes'},
    'sections': [{'key': 'goals', 'label': 'Goals', 'lines': [{'op': 'removed', 'text': 'Old goal'},
      {'op': 'added', 'text': 'New goal'}]}], 'authorship_order': {'changed': true, 'from': ['u2'], 'to': ['u1', 'u2']},
    'parties': {'joined': <String>[], 'left': <String>[]}});
  return fake;
}
