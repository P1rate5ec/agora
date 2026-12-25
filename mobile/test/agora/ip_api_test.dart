import 'dart:convert';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:zulip/agora/api/json_http.dart';
import 'package:zulip/agora/auth/token_provider.dart';
import 'package:zulip/agora/ip/api.dart';

import 'ip_openapi.dart';

void main() {
  test('every call is a route the server has, with only the fields it takes', () async {
    final sent = <http.Request>[];
    final api = IpApi(JsonHttp(baseUrl: Uri.parse('http://api.test'), tokens: DevTokenProvider('t'),
      client: MockClient((r) async {
        sent.add(r);
        final list = RegExp(r'/(mine|shared|groups|members|connections|contributions|subjects|agreements|signed)$');
        return http.Response(jsonEncode(r.method == 'GET' && list.hasMatch(r.url.path) ? <Object?>[] : <String, Object?>{}), 200);
      })));
    const sha = 'a18705787d8716cf0c21de23718aed20ade183d7e0b74c2282c1652278923929';
    final calls = <Future<Object?> Function()>[
      api.me, api.groups, () => api.people(groupId: 'g1'),
      api.mySeals, api.sharedSeals, () => api.seal('s1'), api.sealKeys,
      () => api.createHashSeal({'title': 't', 'note': 'n', 'kind': 'document', 'meta': {'filename': 'a'},
        'release_policy': {'type': 'k_of_n', 'approvers': ['u2'], 'k': 1, 'not_before': null, 'recipients': <String>[]},
        'sha256': sha, 'commit_alg': 'hmac-sha256-salted/v1', 'salt': sha}),
      () => api.createStoredSeal({'title': 't', 'kind': 'idea', 'meta': {'filename': 'a'}, 'release_policy': null,
        'payload_b64': 'aGk='}),
      () => api.approveSeal('s1'), () => api.takeBackApproval('s1'), () => api.replaceApprover('s1', 'u2', 'u3'),
      () => api.checkIn('s1'), () => api.eraseSeal('s1'), () => api.sealProof('s1'), () => api.sealContent('s1'),
      api.ipSettings, api.records, api.sharedRecords, () => api.publicRecords(q: 'soil', kind: 'idea', offset: 20),
      () => api.record('r1'),
      () => api.createRecord({'title': 't', 'sha256': sha, 'visibility': 'group', 'group_id': 'g1', 'patent_safe': true,
        'kind': 'idea', 'description': '', 'license': 'custom', 'license_text': 'x', 'contributors':
          [{'user_id': null, 'name': 'Ann', 'roles': ['data']}], 'ledger_subject_kind': 'project', 'ledger_subject_id': 'p'}),
      () => api.editRecord('r1', {'title': 't', 'description': '', 'license': 'MIT', 'license_text': null,
        'contributors': <Object?>[], 'patent_safe': false}),
      () => api.deleteRecord('r1'), () => api.addRecordVersion('r1', sha, ''), () => api.confirmRecord('r1'),
      () => api.leaveRecord('r1'),
      () => api.setRecordVisibility('r1', {'visibility': 'public', 'group_id': null, 'acknowledge_disclosure': true}),
      () => api.exportRecord('r1'), api.licences, api.myTitles, () => api.publicTitles(limit: 100), () => api.title('t1'),
      () => api.createTitle({'title': 't', 'sha256': sha, 'visibility': 'private', 'group_id': null, 'patent_safe': false,
        'item_kind': 'model', 'owners': [{'user_id': 'u1', 'name': '', 'share_bps': 10000, 'basis': ''}],
        'contributor_ids': <String>[], 'ownership_basis': ''}),
      () => api.editTitle('t1', {'patent_safe': true}),
      () => api.editTitle('t1', {'visibility': 'public', 'acknowledge_disclosure': true}),
      () => api.deleteTitle('t1'), () => api.addTitleVersion('t1', sha, 'n'), () => api.cosign('t1'),
      () => api.leaveTitle('t1'), () => api.dispute('t1', 'no'), () => api.withdrawDispute('t1'), () => api.object('t1', 'no'),
      () => api.addSource('t1', {'external': {'name': 'n', 'url': '', 'kind': 'code'}, 'licence': null, 'consent_ref': null,
        'evidence': <String>[]}),
      () => api.removeSource('t1', 'e1'),
      () => api.setTerms('t1', {'licence_key': 'custom', 'field_of_use': null, 'expires_on': '2027-01-01',
        'custom_text': 'x', 'declared': {'commercial': true}}),
      () => api.trail('t1'), () => api.exportTrail('t1'), () => api.transfer('t1', 'u2', 2500, ''),
      () => api.proposeOwners('t1', [{'user_id': 'u1', 'name': '', 'share_bps': 10000, 'basis': ''}], []),
      () => api.titleChanges('t1'), api.myChanges, () => api.agreeChange('c1'), () => api.refuseChange('c1'),
      () => api.check({'item_id': 't1', 'purpose': 'research', 'field': 'x', 'on': '2027-01-01', 'derivative': false}),
      api.reports, () => api.report('p1'), () => api.deleteReport('p1'),
      () => api.contributions('g1', subjectId: 'p'), () => api.subjects('g1'),
      () => api.logWork({'group_id': 'g1', 'subject_id': 'p', 'kind': 'code', 'description': 'd', 'links': <String>[],
        'hashes': [sha], 'date': '2026-01-02', 'corrects_id': 'c1', 'credit_roles': <String>[]}),
      () => api.review('c1', 'dispute', 'why'), () => api.retract('c1'), () => api.credit('g1', 'p'),
      () => api.creditFile('g1', 'p', 'jats'), () => api.creditMapping('g1'),
      () => api.setCreditMapping('g1', 'code', ['Software']), api.agreementTemplate, () => api.agreements('g1'),
      api.signedAgreements, () => api.agreement('a1'), () => api.createAgreement('g1', 'Paper'),
      () => api.editAgreement('a1', {'title': 't', 'sections': {'goals': 'x'}, 'authorship_order': ['u1'],
        'change_note': '', 'base_sha256': sha}),
      () => api.diff('a1', 1, 2), () => api.agreementDocument('a1', 2), () => api.propose('a1'), () => api.sign('a1', 1, sha),
      () => api.withdrawAgreement('a1', 'r'), () => api.amend('a1', 'n'), () => api.endAgreement('a1', 'r'),
    ];
    for (final call in calls) {
      await call();
    }
    check(sent.length).isGreaterOrEqual(calls.length);
    check([for (final r in sent) ?contractProblem(r)]).isEmpty();
    check(sent.every((r) => r.headers['Authorization'] == 'Bearer t')).isTrue();
  });

  test('the check against the contract catches a wrong field and a wrong route', () {
    final bad = http.Request('POST', Uri.parse('http://api.test/v1/seal/hash'))..body = jsonEncode({'sha': 'x'});
    check(contractProblem(bad)).isNotNull();
    check(contractProblem(http.Request('GET', Uri.parse('http://api.test/v1/seal/nothing/here')))).isNotNull();
  });
}
