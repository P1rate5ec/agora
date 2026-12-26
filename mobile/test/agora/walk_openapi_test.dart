/// Walks every call of the money, IP and social screens' clients and checks each request against the API's own
/// description (ip_openapi.dart): the route exists, query names are known, and the body fits. A new method in one of
/// these files fails the test until it is listed here.
library;

import 'dart:io';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:zulip/agora/api/agora_client.dart';
import 'package:zulip/agora/api/json_http.dart';
import 'package:zulip/agora/auth/token_provider.dart';
import 'package:zulip/agora/ip/api.dart';
import 'package:zulip/agora/money/deals_api.dart';
import 'package:zulip/agora/money/ideamarket_api.dart';
import 'package:zulip/agora/money/lookthenpay_api.dart';
import 'package:zulip/agora/money/payments_api.dart';
import 'package:zulip/agora/social/api/business_api.dart';
import 'package:zulip/agora/social/api/settleit_api.dart';
import 'package:zulip/agora/social/api/surveys_api.dart';
import 'package:zulip/agora/social/api/tickles_api.dart';

import 'ip_openapi.dart';

const _id = 'a1';
final _sha = 'a' * 64;

typedef _Calls = Map<String, Future<Object?> Function()>;

/// The public methods of the client class in [file].
Set<String> _methods(String file) => {
  for (final m in RegExp(r'^  Future<[^=]*> ([a-z]\w*)\(', multiLine: true)
    .allMatches(File('lib/agora/$file').readAsStringSync())) m.group(1)!,
};

void main() {
  final sent = <http.Request>[];
  late JsonHttp h;

  setUp(() {
    sent.clear();
    h = JsonHttp(baseUrl: Uri.parse('http://api.test'), tokens: DevTokenProvider('dev:a'),
      client: MockClient((r) async {
        sent.add(r);
        return http.Response('{}', 200);
      }));
  });

  Future<void> walk(_Calls calls) async {
    final problems = <String>[];
    for (final MapEntry(key: name, value: call) in calls.entries) {
      final before = sent.length;
      try {
        await call();
      } on Object catch (_) {
        // The answer is an empty object: a reader may give up on it, after the request was sent.
      }
      if (sent.length == before) problems.add('$name sent nothing');
      for (final r in sent.skip(before)) {
        final problem = contractProblem(r);
        if (problem != null) problems.add('$name: $problem');
      }
    }
    check(problems).isEmpty();
  }

  /// [calls] may name one method twice as "name (case)".
  void complete(_Calls calls, String file) =>
    check({for (final k in calls.keys) k.split(' ').first}).deepEquals(_methods(file));

  test('wallet', () async {
    final a = PaymentsApi(h);
    final calls = <String, Future<Object?> Function()>{
      'config': a.config, 'myWallets': a.myWallets, 'pool': a.pool, 'myShares': a.myShares,
      'groupWallets': () => a.groupWallets(_id), 'groupShares': () => a.groupShares(_id), 'plans': () => a.plans(_id),
      'statement': () => a.statement(_id, cursor: 'c'), 'topups': () => a.topups(_id),
      'waive': () => a.waive(_id), 'askPool': () => a.askPool(_id),
      'setPlanActive': () => a.setPlanActive(_id, active: false), 'cancelPlan': () => a.cancelPlan(_id),
    };
    complete(calls, 'money/payments_api.dart');
    await walk(calls);
  });

  test('deals', () async {
    final a = DealsApi(h);
    final calls = <String, Future<Object?> Function()>{
      'deals': a.deals, 'fees': a.fees, 'maxChangeRounds': a.maxChangeRounds, 'mediatorCases': a.mediatorCases,
      'deal': () => a.deal(_id), 'history': () => a.history(_id), 'receipts': () => a.receipts(_id),
      'workName': () => a.workName(_id), 'propose': () => a.propose(_id), 'sign': () => a.sign(_id, _sha),
      'cancel': () => a.cancel(_id, 'Changed plans'), 'deliver': () => a.deliver(_id, 's1', 'Done', [_sha]),
      'approve': () => a.approve(_id, 's1'), 'askForChanges': () => a.askForChanges(_id, 's1', 'Redo it'),
      'releaseOnCheck': () => a.releaseOnCheck(_id, 's1'), 'retryPayout': () => a.retryPayout(_id, 's1'),
      'openDispute': () => a.openDispute(_id, 'It is not what was agreed.', [_sha]),
      'addToCase': () => a.addToCase(_id, 'One more thing to know.', [_sha]),
      'withdrawDispute': () => a.withdrawDispute(_id), 'offer': () => a.offer(_id, 5000, 'Half each'),
      'acceptOffer': () => a.acceptOffer(_id, 'o1'), 'withdrawOffer': () => a.withdrawOffer(_id),
      'nameArbiter': () => a.nameArbiter(_id, 'u2'), 'drawArbiters': () => a.drawArbiters(_id),
      'strikeArbiter': () => a.strikeArbiter(_id, 'u2'), 'answerArbiter': () => a.answerArbiter(_id, accept: true),
      'decide': () => a.decide(_id, 'split', buyerBps: 5000),
      'resolve': () => a.resolve(_id, 5000, 'Both did part of what was agreed.'),
    };
    complete(calls, 'money/deals_api.dart');
    await walk(calls);
  });

  test('idea market', () async {
    final a = IdeaMarketApi(h);
    final terms = <String, Object?>{};
    final calls = <String, Future<Object?> Function()>{
      'ideas': () => a.ideas(q: 'x', mine: true, forMe: true, cursor: 'c'), 'idea': () => a.idea(_id),
      'leakCheck': () => a.leakCheck('A public line', 'The full text of the idea.'),
      'create': () => a.create(title: 'A title', teaser: 'A teaser for it', fullText: 'The full text of the idea.',
        fields: ['biology'], terms: terms),
      'create (public)': () => a.create(title: 'A title', teaser: 'A teaser for it', confirmOverlap: true,
        fullText: 'The full text of the idea.', fields: [], terms: terms, publish: true, acknowledgeDisclosure: true),
      'edit': () => a.edit(_id, title: 'A title', teaser: 'A teaser for it', fields: [], terms: terms,
        acknowledgeDisclosure: true),
      'publish': () => a.publish(_id, acknowledgeDisclosure: true),
      'reopen': () => a.reopen(_id), 'reopen (again public)': () => a.reopen(_id, acknowledgeDisclosure: true),
      'withdraw': () => a.withdraw(_id), 'report': () => a.report(_id, 'spam', 'Why'),
      'findSimilar': () => a.findSimilar(_id),
      'score': () => a.score(_id, novelty: 3, specificity: 3, feasibility: 3, note: 'Clear'),
      'removeScore': () => a.removeScore(_id), 'scoresReceived': () => a.scoresReceived(_id),
      'scoresGiven': a.scoresGiven, 'builders': () => a.builders(_id), 'invite': () => a.invite(_id, 'u2'),
      'interest': () => a.interest(_id, 'I have built two of these.'), 'matches': () => a.matches(ideaId: _id),
      'match': () => a.match(_id), 'accept': () => a.accept(_id), 'decline': () => a.decline(_id),
      'stepBack': () => a.stepBack(_id), 'changeTerms': () => a.changeTerms(_id, terms),
      'sign': () => a.sign(_id, _sha), 'overlap': () => a.overlap(_id, 'My own earlier notes cover this.'),
    };
    complete(calls, 'money/ideamarket_api.dart');
    await walk(calls);
  });

  test('look then pay', () async {
    final a = LookThenPayApi(h);
    final listing = Listing({'id': _id, 'descriptor': {'title': 'A file', 'kind': 'dataset'}});
    final calls = <String, Future<Object?> Function()>{
      'listings': () => a.listings(q: 'x', kind: 'dataset', mine: true, cursor: 'c'), 'listing': () => a.listing(_id),
      'edit': () => a.edit(listing, title: 'A file', description: 'What is in it', licence: 'CC-BY', price: 500),
      'withdraw': () => a.withdraw(_id), 'relist': () => a.relist(_id), 'remove': () => a.remove(_id),
      'report': () => a.report(_id, 'spam', 'Why'),
      'purchases': () => a.purchases(role: 'buyer', listingId: _id, cursor: 'c'), 'purchase': () => a.purchase(_id),
      'check': () => a.check(_id), 'stop': () => a.stop(_id), 'key': () => a.key(_id), 'file': () => a.file(_id),
      'received': () => a.received(_id),
    };
    complete(calls, 'money/lookthenpay_api.dart');
    await walk(calls);
  });

  test('seals, registry, Clean Title and ledger', () async {
    final a = IpApi(h);
    final calls = <String, Future<Object?> Function()>{
      'me': a.me, 'groups': a.groups, 'people': () => a.people(groupId: _id),
      'mySeals': a.mySeals, 'sharedSeals': a.sharedSeals, 'seal': () => a.seal(_id), 'sealKeys': a.sealKeys,
      'createHashSeal': () => a.createHashSeal({'sha256': _sha, 'title': 'A seal'}),
      'createStoredSeal': () => a.createStoredSeal({'payload_b64': 'aGVsbG8=', 'title': 'A seal'}),
      'approveSeal': () => a.approveSeal(_id), 'takeBackApproval': () => a.takeBackApproval(_id),
      'replaceApprover': () => a.replaceApprover(_id, 'u2', 'u3'), 'checkIn': () => a.checkIn(_id),
      'eraseSeal': () => a.eraseSeal(_id), 'sealProof': () => a.sealProof(_id), 'sealContent': () => a.sealContent(_id),
      'ipSettings': a.ipSettings, 'records': a.records, 'sharedRecords': a.sharedRecords,
      'publicRecords': () => a.publicRecords(q: 'x', kind: 'dataset'), 'record': () => a.record(_id),
      'createRecord': () => a.createRecord({'kind': 'dataset', 'title': 'A record', 'sha256': _sha, 'license': 'CC-BY-4.0'}),
      'editRecord': () => a.editRecord(_id, {'title': 'A record', 'acknowledge_disclosure': true}),
      'deleteRecord': () => a.deleteRecord(_id), 'addRecordVersion': () => a.addRecordVersion(_id, _sha, 'Second'),
      'confirmRecord': () => a.confirmRecord(_id), 'leaveRecord': () => a.leaveRecord(_id),
      'setRecordVisibility': () => a.setRecordVisibility(_id, {'visibility': 'public', 'acknowledge_disclosure': true}),
      'exportRecord': () => a.exportRecord(_id),
      'licences': a.licences, 'myTitles': a.myTitles, 'publicTitles': () => a.publicTitles(q: 'x', kind: 'dataset'),
      'title': () => a.title(_id), 'createTitle': () => a.createTitle({'item_kind': 'dataset', 'title': 'A title', 'sha256': _sha}),
      'editTitle': () => a.editTitle(_id, {'title': 'A title'}), 'deleteTitle': () => a.deleteTitle(_id),
      'addTitleVersion': () => a.addTitleVersion(_id, _sha, 'Second'), 'cosign': () => a.cosign(_id),
      'leaveTitle': () => a.leaveTitle(_id), 'dispute': () => a.dispute(_id, 'This is my own work, not theirs.'),
      'withdrawDispute': () => a.withdrawDispute(_id), 'object': () => a.object(_id, 'This is my own work.'),
      'addSource': () => a.addSource(_id, {'parent_title_id': 't2'}),
      'removeSource': () => a.removeSource(_id, 'e1'),
      'setTerms': () => a.setTerms(_id, {'licence_key': 'cc-by-4.0', 'acknowledge_disclosure': true}),
      'trail': () => a.trail(_id), 'exportTrail': () => a.exportTrail(_id),
      'transfer': () => a.transfer(_id, 'u2', 1000, 'As agreed'),
      'proposeOwners': () => a.proposeOwners(_id, [{'user_id': 'u2', 'share_bps': 10000}], ['u2']),
      'titleChanges': () => a.titleChanges(_id), 'myChanges': a.myChanges,
      'agreeChange': () => a.agreeChange(_id), 'agreeChange (public)': () => a.agreeChange(_id, acknowledgeDisclosure: true),
      'refuseChange': () => a.refuseChange(_id),
      'check': () => a.check({'item_id': _id, 'derivative': true}), 'reports': a.reports, 'report': () => a.report(_id),
      'deleteReport': () => a.deleteReport(_id),
      'contributions': () => a.contributions(_id, subjectId: 's1'), 'subjects': () => a.subjects(_id),
      'logWork': () => a.logWork({'group_id': _id, 'subject_id': 's1', 'kind': 'analysis', 'description': 'Ran it'}),
      'review': () => a.review(_id, 'confirm'), 'retract': () => a.retract(_id),
      'credit': () => a.credit(_id, 's1'), 'creditFile': () => a.creditFile(_id, 's1', 'json'),
      'creditMapping': () => a.creditMapping(_id),
      'setCreditMapping': () => a.setCreditMapping(_id, 'analysis', ['formal_analysis']),
      'agreementTemplate': a.agreementTemplate, 'agreements': () => a.agreements(_id),
      'signedAgreements': a.signedAgreements, 'agreement': () => a.agreement(_id),
      'createAgreement': () => a.createAgreement(_id, 'Our agreement'),
      'editAgreement': () => a.editAgreement(_id, {'title': 'Our agreement'}), 'diff': () => a.diff(_id, 1, 2),
      'agreementDocument': () => a.agreementDocument(_id, 1), 'propose': () => a.propose(_id),
      'sign': () => a.sign(_id, 1, _sha), 'withdrawAgreement': () => a.withdrawAgreement(_id, 'Start again'),
      'amend': () => a.amend(_id, 'New author'), 'endAgreement': () => a.endAgreement(_id, 'Project is over'),
    };
    complete(calls, 'ip/api.dart');
    await walk(calls);
  });

  test('tickles', () async {
    final a = TicklesApi(h);
    final calls = <String, Future<Object?> Function()>{
      'list': a.list, 'get': () => a.get(_id),
      'create': () => a.create(groupId: _id, title: 'What if', premise: '', kind: 'hypothetical', visibility: 'private'),
      'proposals': () => a.proposals(_id, offset: 50),
      'propose': () => a.propose(_id, 'Next', parentCanonId: 'c1', branchName: 'Loud'),
      'editProposal': () => a.editProposal('p1', 'Better'), 'withdraw': () => a.withdraw('p1'),
      'canon': () => a.canon(_id, 100), 'vote': () => a.vote('p1', 'yes', 'v1'), 'rate': () => a.rate(_id, 3),
      'addEvidence': () => a.addEvidence(_id, url: 'https://example.org', title: 'A paper', note: '', direction: 'toward'),
      'weigh': () => a.weigh('e1', 'holds'), 'dropEvidence': () => a.dropEvidence('e1'),
      'report': () => a.report('canon', 'c1', 'spam', 'Why'),
    };
    complete(calls, 'social/api/tickles_api.dart');
    await walk(calls);
  });

  test('settle it', () async {
    final a = SettleApi(h);
    final calls = <String, Future<Object?> Function()>{
      'list': a.list, 'get': () => a.get(_id), 'create': () => a.create('u2', 'Does it scale?'),
      'respondInvite': () => a.respondInvite(_id, true), 'withdraw': () => a.withdraw(_id),
      'keepRunning': () => a.keepRunning(_id),
      'claim': () => a.claim(_id, claim: 'It scales.', prediction: 'Linear cost.', wouldChangeMind: 'Quadratic cost.'),
      'propose': () => a.propose(_id, protocol: 'Run it at ten sizes.', outcomes: {'a': 'Linear', 'b': 'Not linear'},
        inconclusive: 'Too noisy to say'),
      'sign': () => a.sign(_id, 1, 'What both sides read.'), 'unsign': () => a.unsign(_id),
      'report': () => a.report(_id, 'It names someone.'), 'candidates': () => a.candidates(_id, 'rheology'),
      'proposeRunner': () => a.proposeRunner(_id, 'u3'), 'approveRunner': () => a.approveRunner(_id),
      'rejectRunner': () => a.rejectRunner(_id), 'answerRun': () => a.answerRun(_id, true),
      'stepDown': () => a.stepDown(_id),
      'submitResult': () => a.submitResult(_id, outcome: 'a', observations: 'Linear at all ten.', evidenceUrl: ''),
      'answerResult': () => a.answerResult(_id, 'acknowledged'), 'addResponse': () => a.addResponse(_id, 'I expected that.'),
      'publish': () => a.publish(_id, true),
    };
    complete(calls, 'social/api/settleit_api.dart');
    await walk(calls);
  });

  test('surveys and polls', () async {
    final a = SurveysApi(h);
    final questions = <Json>[{'type': 'single', 'text': 'Which?', 'options': ['A', 'B']}];
    final calls = <String, Future<Object?> Function()>{
      'prefs': a.prefs, 'setPrefs': () => a.setPrefs(optedIn: true, showSponsored: false),
      'available': a.available, 'answered': a.answered, 'mine': a.mine, 'take': () => a.take(_id),
      'answer': () => a.answer(_id, consent: true, answers: {'q1': 'A'}),
      'withdrawAnswers': () => a.withdrawAnswers(_id), 'report': () => a.report(_id, 'spam'),
      'reaction': () => a.reaction(_id), 'react': () => a.react(_id, 'up'), 'comments': () => a.comments(_id),
      'addComment': () => a.addComment(_id, 'Good one'), 'removeComment': () => a.removeComment('c1'),
      'reportComment': () => a.reportComment('c1', 'spam'), 'owned': () => a.owned(_id),
      'createPoll': () => a.createPoll(groupId: _id, title: 'A poll', description: '', questions: questions),
      'updatePoll': () => a.updatePoll(_id, title: 'A poll', description: '', questions: questions),
      'publishPoll': () => a.publishPoll(_id), 'close': () => a.close(_id), 'extend': () => a.extend(_id, 3),
      'remove': () => a.remove(_id), 'results': () => a.results(_id),
    };
    complete(calls, 'social/api/surveys_api.dart');
    await walk(calls);
  });

  test('business', () async {
    final a = BusinessApi(h);
    final calls = <String, Future<Object?> Function()>{
      'directory': () => a.directory(q: 'x', kind: 'startup'), 'org': () => a.org('acme'),
      'report': () => a.report('acme', 'spam', 'Why'), 'briefs': a.briefs,
      'raiseHand': () => a.raiseHand(_id, 'I can help'), 'withdrawHand': () => a.withdrawHand('h1'), 'me': a.me,
      'setOptIn': () => a.setOptIn({'hiring'}), 'stopAll': a.stopAll, 'mute': () => a.mute('acme', true),
      'answerIntro': () => a.answerIntro('i1', true), 'answerSeat': () => a.answerSeat('s1', false),
      'peekInvite': () => a.peekInvite('a-long-invite-code'), 'redeemInvite': () => a.redeemInvite('a-long-invite-code'),
    };
    complete(calls, 'social/api/business_api.dart');
    await walk(calls);
  });

  test('the shared calls these screens make, and the app header', () async {
    final a = AgoraClient(h);
    await walk({'me': a.me, 'myGroups': a.myGroups, 'groupMembers': () => a.groupMembers(_id),
      'profileOf': () => a.profileOf(_id), 'connections': a.groupAdmin.connections});
    for (final r in sent) {
      check(r.headers['X-Agora-Client']).equals(agoraClientName);
    }
  });
}
