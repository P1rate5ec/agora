/// A group's own rules, votes and disputes (`services/agora/modules/governance/router.py`).
library;

import 'json_http.dart';

/// The ready-made rule sets a group can start from.
const charterTemplates = {'standard': 'Standard', 'small_team': 'Small team', 'open_community': 'Open community'};

String charterTemplateWords(String template) => switch (template) {
  'small_team' => 'Everyone votes and everyone must agree.',
  'open_community' => 'A quarter of the group votes, and two thirds of them must agree.',
  _ => 'Half of the group votes, and more must say yes than no.',
};

class Charter {
  const Charter({this.version = 0, this.template = '', this.adopted = false, this.rules = const {}});

  factory Charter.fromJson(Json j) => Charter(version: integer(j['version']), template: str(j['template']),
    adopted: boolean(j['adopted']), rules: obj(j['rules']));

  final int version;
  final String template;

  /// False while the group has not chosen rules: the standard ones apply then.
  final bool adopted;
  final Json rules;

  double get quorum => number(rules['quorum']);
  int get hours => integer(rules['duration_hours']);

  /// What the rules say, in sentences.
  List<(String, String)> get words => [
    ('Voting', str(rules['voting'])),
    ('A vote passes when', '${(quorum * 100).round()}% of the members vote and '
      '${thresholdWords(str(rules['threshold']))}.'),
    ('A vote is open for', hours % 24 == 0 && hours > 0 ? '${hours ~/ 24} ${hours == 24 ? 'day' : 'days'}' : '$hours hours'),
    ('New members', str(rules['membership'])),
    ('Credit', str(rules['credit'])),
    ('Money', str(rules['money'])),
  ];
}

String thresholdWords(String threshold) => switch (threshold) {
  'unanimous' => 'every member says yes',
  'two_thirds' => 'two thirds of the yes and no votes are yes',
  _ => 'more say yes than no',
};

class Tally {
  const Tally({this.yes = 0, this.no = 0, this.abstain = 0, this.eligible = 0});

  factory Tally.fromJson(Json j) => Tally(yes: integer(j['yes']), no: integer(j['no']), abstain: integer(j['abstain']),
    eligible: integer(j['eligible']));

  final int yes, no, abstain, eligible;
}

class Proposal {
  const Proposal({required this.id, this.groupId = '', this.proposerId = '', this.title = '', this.action = 'custom',
    this.status = 'open', this.closesAt, this.myVote, this.tally, this.payload = const {}, this.failed = false});

  factory Proposal.fromJson(Json j) => Proposal(id: str(j['id']), groupId: str(j['group_id']),
    proposerId: str(j['proposer_id']), title: str(j['title']), action: str(j['action']), status: str(j['status']),
    closesAt: date(j['closes_at']), myVote: strOrNull(j['my_vote']), payload: obj(j['payload']),
    failed: obj(j['handler_result'])['error'] != null,
    tally: j['result'] is Map ? Tally.fromJson(obj(j['result'])) : null);

  final String id, groupId, proposerId, title, action, status;
  final DateTime? closesAt;
  final String? myVote;

  /// Only once the vote is over: nobody sees how it stands while it is open.
  final Tally? tally;
  final Json payload;

  /// It passed, but what it should have done did not work.
  final bool failed;

  bool get open => status == 'open';

  String get kindWords => switch (action) {
    'change_charter' => 'Change the rules to: ${charterTemplates[payload['template']] ?? 'new rules'}',
    'admit_member' => 'Admit a member',
    'dispute_step1' => 'A dispute',
    'custom' => 'A decision',
    _ => action.replaceAll('_', ' '),
  };

  String get statusWords => switch (status) {
    'open' => 'Open', 'passed' => 'Passed', 'failed' => 'Did not pass', 'no_quorum' => 'Too few people voted',
    'cancelled' => 'Taken back', _ => status};
}

const disputeKinds = {'contribution': 'Who contributed what', 'authorship': 'Authorship', 'agreement': 'An agreement',
  'conduct': 'Conduct', 'other': 'Something else'};

class Dispute {
  const Dispute({required this.id, this.kind = 'other', this.about = '', this.parties = const [], this.statement = '',
    this.status = '', this.groupId, this.proposalId, this.resolution, this.responses = const {}, this.outcome,
    this.mediate = false, this.mediatorAssigned = false});

  factory Dispute.fromJson(Json j) => Dispute(id: str(j['id']), kind: str(j['subject_kind']),
    about: str(j['subject_id']), parties: strList(j['parties']), statement: str(j['statement']),
    status: str(j['status']), groupId: strOrNull(j['group_id']), proposalId: strOrNull(j['proposal_id']),
    resolution: strOrNull(j['resolution']), outcome: strOrNull(j['outcome']), mediate: boolean(j['you_mediate']),
    mediatorAssigned: boolean(j['mediator_assigned']),
    responses: {for (final e in obj(j['responses']).entries) e.key: str(e.value)});

  final String id, kind, about, statement, status;
  final List<String> parties;
  final String? groupId, proposalId, resolution, outcome;
  final Map<String, String> responses;

  /// This member is its mediator.
  final bool mediate;
  final bool mediatorAssigned;

  String get statusWords => switch (status) {
    'group_vote' => 'The group is voting on it',
    'awaiting_mediator' => 'Waiting for a neutral mediator',
    'mediation' => resolution == null ? 'A mediator is working on it' : 'A resolution is proposed',
    'arbitration_referred' => 'Referred to outside arbitration',
    'resolved' => 'Resolved', 'unresolved' => 'Ended without agreement', _ => status.replaceAll('_', ' ')};
}

class GovernanceClient {
  const GovernanceClient(this.http);

  final JsonHttp http;
  static const _g = '/v1/governance';

  String _group(String id) => '$_g/groups/${Uri.encodeComponent(id)}';
  String _dispute(String id) => '$_g/disputes/${Uri.encodeComponent(id)}';

  Future<Charter> charter(String groupId) async =>
    Charter.fromJson(obj(await http.get('${_group(groupId)}/charter')));

  /// A group's first rules (admins); later changes go to a vote.
  Future<Charter> adopt(String groupId, String template) async =>
    Charter.fromJson(obj(await http.post('${_group(groupId)}/charter', body: {'template': template})));

  Future<List<Proposal>> proposals(String groupId) async =>
    [for (final p in objList(await http.get('${_group(groupId)}/proposals'))) Proposal.fromJson(p)];

  Future<Proposal> propose(String groupId, {required String action, required String title,
      Json payload = const {}}) async => Proposal.fromJson(obj(await http.post('${_group(groupId)}/proposals',
    body: {'action': action, 'title': title, 'payload': payload})));

  /// [choice] is `yes`, `no` or `abstain`. A vote cannot be changed.
  Future<void> vote(String proposalId, String choice) =>
    http.post('$_g/proposals/${Uri.encodeComponent(proposalId)}/vote', body: {'choice': choice});

  Future<List<Dispute>> disputes() async =>
    [for (final d in objList(await http.get('$_g/disputes'))) Dispute.fromJson(d)];

  Future<Dispute> dispute(String id) async => Dispute.fromJson(obj(await http.get(_dispute(id))));

  Future<Dispute> openDispute({required String groupId, required String kind, required String about,
      required List<String> parties, required String statement}) async =>
    Dispute.fromJson(obj(await http.post('$_g/disputes', body: {'group_id': groupId, 'subject_kind': kind,
      'subject_id': about, 'parties': parties, 'statement': statement})));

  Future<void> respond(String id, bool accept) => http.post('${_dispute(id)}/respond', body: {'accept': accept});

  /// The mediator's own notes; nobody else can read them.
  Future<List<String>> notes(String id) async =>
    [for (final n in objList(await http.get('${_dispute(id)}/notes'))) str(n['note'])];

  Future<void> addNote(String id, String note) => http.post('${_dispute(id)}/notes', body: {'note': note});

  Future<void> proposeResolution(String id, String text) =>
    http.post('${_dispute(id)}/resolution', body: {'resolution': text});
}
