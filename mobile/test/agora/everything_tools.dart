import 'fake_http.dart';

/// The tools that open in waves, with something in every list. The shapes are the server's (`services/agora/modules/`),
/// the times are far enough away that nothing is over.
const _when = '2026-12-20T10:00:00Z';
const _later = '2099-01-05T15:00:00Z';

Map<String, Object?> pieceJson(String id, {Map<String, Object?> more = const {}}) => {'id': id, 'author_id': 'u2',
  'author_name': 'Bob Reyes', 'title': 'Need NMR', 'description': 'Two samples', 'skills': ['NMR', 'Stan'],
  'field': 'Chemistry', 'offers': ['acknowledgement', 'coauthorship'], 'visibility': 'targeted', 'status': 'open',
  'created_at': _when, 'mine': false, 'group_name': null, 'my_status': 'pinged', 'why': 'You list NMR', 'my_note': '',
  'source': 'match', 'referred_by_name': null, 'asked_at': _when, ...more};

Map<String, Object?> myPieceJson(String id, {Map<String, Object?> more = const {}}) => {'id': id, 'author_id': 'u1',
  'author_name': 'Ada Byron', 'title': 'Our model diverges', 'description': '', 'skills': ['Julia'], 'field': '',
  'offers': ['skill_swap'], 'visibility': 'board', 'status': 'open', 'created_at': _when, 'mine': true,
  'group_name': 'Bayes club', 'group_id': 'g1', 'helper_id': null, 'helper_name': null, 'outcome': null,
  'resolution_note': '', 'closed_at': null, 'asked': 5, 'helping': 2, 'declined': 1, ...more};

const helpersJson = [
  {'user_id': 'u5', 'display_name': 'Dana Kim', 'note': 'I did this once', 'why': 'Same methods', 'source': 'match',
    'referred_by_name': null, 'responded_at': _when, 'connection': 'none'},
  {'user_id': 'u7', 'display_name': 'Eli Ono', 'note': '', 'why': '', 'source': 'referral',
    'referred_by_name': 'Bob Reyes', 'responded_at': _when, 'connection': 'connected'}];

Map<String, Object?> opinionJson(String id, String role, String state, List<String> actions,
    {Map<String, Object?> more = const {}}) => {'id': id, 'role': role, 'state': state, 'actions': actions,
  'question': 'Is this p-value right?', 'teaser': 'A question about statistics', 'confidential': true,
  'step': 'team', 'claimed_step': null, 'step_deadline': _later, 'review_until': null, 'accepted_by': null,
  'ended_why': null, 'created_at': _when, 'answer': null, ...more};

const opinionAnswerJson = {'text': 'It is, for one test.', 'withheld': null, 'confidence': 0.7,
  'references': ['Doe 2020'], 'step': 'experts', 'responder': {'user_id': 'u5', 'display_name': 'Dana Kim',
    'verified': true, 'evidence': {'relevant_works': 3}}};

const expertJson = {'fields': ['Statistics'], 'available': true, 'availability_note': '', 'institution': 'Rama',
  'accepts_confidential': true, 'weekly_cap': 3, 'verified': true, 'taken_this_week': 1,
  'evidence': {'fields': {'Statistics': {'n': 2, 'titles': <String>[]}}},
  'quality': {'answers': 4, 'acceptance_rate': 0.75}};

Map<String, Object?> deskJson(String id, {Map<String, Object?> more = const {}}) => {'id': id, 'slug': 'soil-cores',
  'title': 'Soil cores at depth', 'authors': ['A. Byron'], 'year': 2025, 'status': 'active', 'role': 'owner',
  'desk_owner': {'display_name': 'Ada Byron'}, 'waiting': 2, 'away': true, 'away_message': 'On fieldwork.',
  'digest': 'daily', 'ai_ready': true, 'ai_answers': true, 'ai_answers_wanted': true, 'approved_count': 1,
  'doi': '10.1/x', ...more};

Map<String, Object?> deskQuestionJson(String id, String status, {Map<String, Object?> more = const {}}) => {'id': id,
  'text': 'Which core size $id?', 'status': status, 'answer': status == 'escalated' ? '' : 'Five centimetres.',
  'answered_by': status == 'escalated' ? null : 'author', 'draft_answer': '', 'escalation_reason': 'no_notes',
  'sources': <Object>[], 'ask_count': 2, 'published': false, 'asker_is_member': true, 'asker_ignored': false, 'ai_ok': true,
  'created_at': _when, ...more};

Map<String, Object?> readJson(String id, {int left = 60}) => {'assignment_id': id, 'status': 'opened',
  'title': 'Fungi and rain', 'text': left > 0 ? 'The abstract text' : null, 'notice': 'Please keep it to yourself.',
  'window_seconds': 60, 'seconds_left': left, 'answer_deadline': _later, 'questions': {'about': 'What is this about?',
    'found': 'What did they find?', 'matters': 'Why does it matter?', 'confused': 'What confused you?'}};

const coldMeJson = {'volunteer': true, 'reads_given': 2, 'helpful_reads': 1, 'readers_next': 4, 'reads_left_today': 3,
  'ai_ready': true, 'ai_opted_in': true};

Map<String, Object?> readingJson(String id, {Map<String, Object?> more = const {}}) => {'id': id, 'label': 'Reader 1',
  'ai': false, 'understood': {'about': 'Fungi', 'found': 'They like rain', 'matters': 'Crops', 'confused': 'The units'},
  'helpful': null, 'can_thank_by_name': true, 'terms_missed': ['hyphae'], ...more};

Map<String, Object?> submissionJson({Map<String, Object?> more = const {}}) => {'id': 'cs1', 'title': 'Fungi and rain',
  'status': 'open', 'readers_wanted': 3, 'pending_readers': 1, 'open_until': _later, 'abstract': 'Fungi grow. ' * 20,
  'readings': [readingJson('cr1'), readingJson('cr2', more: {'ai': true, 'label': 'AI reader'})],
  'terms_missed_by_all': ['hyphae'], 'comparison': 'They got the main point.', 'comparison_by': 'llm', 'seal_id': 'x',
  'opened_by': 3, 'max_opens': 5,
  'created_at': _when, ...more};

Map<String, Object?> roomJson({Map<String, Object?> more = const {}}) => {'id': 'pr1', 'group_id': 'g1', 'is_host': true,
  'archived': false, 'audience': 'mine', 'paper': {'title': 'Rain and fungi', 'abstract': 'Fungi like rain.',
    'authors': ['Doe', 'Roe'], 'year': 2024, 'url': 'https://doi.org/10.1/x', 'details': 'found', 'can_edit': false},
  'summary': 'Rain helps fungi.', 'summary_state': 'ready', 'summary_hidden': false, 'member_summary': null,
  'questions': ['How much rain?'], 'questions_are_ai': true, 'links': [{'kind': 'code', 'url': 'https://code.test/x'}],
  'members': [{'user_id': 'u1', 'display_name': 'Ada Byron', 'is_agent': false, 'host': true, 'is_me': true, 'linkable': true},
    {'user_id': 'u5', 'display_name': 'Dana Kim', 'is_agent': false, 'host': false, 'is_me': false, 'linkable': true},
    {'user_id': 'a1', 'display_name': 'Scribe', 'is_agent': true, 'host': false, 'is_me': false, 'linkable': false}],
  ...more};

const doorJson = {'id': 'pr2', 'title': 'Deep soil', 'authors': ['Poe'], 'year': 2023, 'people': 2,
  'host': {'user_id': 'u5', 'display_name': 'Dana Kim'}};

Map<String, Object?> clubJson({Map<String, Object?> more = const {}}) => {'id': 'pc1', 'name': 'Friday papers',
  'group_id': 'g1', 'group_name': 'Bayes club', 'cadence': 'weekly', 'people': 4, 'active': true, 'archived': false,
  'is_organiser': true, 'auto_schedule': false, 'reminders_muted': false, 'queue': [
    {'id': 'q1', 'title': 'Priors again', 'url': 'https://doi.org/10.1/p', 'authors': ['Roe'], 'year': 2022, 'votes': 2,
      'voted': false, 'by': 'Dana Kim', 'can_remove': true}],
  'sessions': [{'id': 'ms1', 'start_at': _later, 'status': 'scheduled', 'fit': 3, 'people': 4, 'suits_me': false,
    'paper': {'id': 'q9', 'title': 'Old bones', 'url': 'https://doi.org/10.1/b', 'authors': ['Poe'], 'year': 1999}},
    {'id': 'ms0', 'start_at': _when, 'status': 'done', 'fit': 3, 'people': 4, 'suits_me': true, 'paper': null}], ...more};

const datasetJson = {'ref': 'hit1', 'modality': 'RNA-seq', 'organism': 'Mouse', 'size_bucket': 'very_large',
  'access_terms': 'on_request', 'conditions': ['bulk']};

Map<String, Object?> dataRequestJson(String id, String status, {Map<String, Object?> more = const {}}) => {'id': id,
  'dataset': datasetJson, 'message': 'We study livers.', 'status': status, 'created_at': _when,
  'conversation_group_id': null, ...more};

void onTools(FakeBackend fake) {
  void on(String path, Object? body) => fake.on('GET /v1/$path', body);
  on('missingpiece/inbox', [pieceJson('m1'), pieceJson('m2', more: {'title': 'Need Stan', 'my_status': 'helping'})]);
  on('missingpiece/requests/mine', [myPieceJson('m3')]);
  on('missingpiece/board', [pieceJson('m4', more: {'my_status': null, 'source': null, 'why': ''})]);
  on('missingpiece/requests/m1', pieceJson('m1'));
  on('missingpiece/requests/m2', pieceJson('m2', more: {'my_status': 'helping', 'my_note': 'Ask me'}));
  on('missingpiece/requests/m3', myPieceJson('m3'));
  on('missingpiece/requests/m3/helpers', helpersJson);
  on('missingpiece/settings', {'pings_enabled': true, 'weekly_limit': 3, 'asked_this_week': 1, 'paid_available': false});
  on('missingpiece/team-invites', [{'invite_id': 'ti1', 'opportunity_title': 'Soil grant', 'opportunity_kind': 'grant',
    'deadline': _later, 'url': 'https://grants.test/1', 'group_id': 'g9', 'inviter_id': 'u5', 'inviter_name': 'Dana Kim',
    'status': 'invited', 'created_at': _when}]);
  on('missingpiece/team-asks', [{'ask_id': 'ta1', 'asker_id': 'u5', 'asker_name': 'Dana Kim', 'why': 'Same methods',
    'status': 'asked', 'created_at': _when, 'opportunity': {'id': 'o1', 'kind': 'grant', 'title': 'Pilot grant',
      'description': 'For two fields.', 'fields': <String>[], 'deadline': null, 'url': ''}}]);
  on('missingpiece/team-asks/sent', [{'opportunity_id': 'o2', 'asked': 5, 'can_ask': false, 'next_ask_at': null, 'team': null,
    'opportunity': {'id': 'o2', 'title': 'Ocean workshop'},
    'interested': [{'user_id': 'u7', 'display_name': 'Eli Ono', 'why': '', 'invited': false}]}]);
  on('missingpiece/teams', [{'group_id': 'g1', 'name': 'Team: Soil grant', 'opportunity_title': 'Soil grant',
    'created_at': _when, 'people': [{'user_id': 'u5', 'display_name': 'Dana Kim', 'status': 'invited'}]}]);

  on('secondopinion/escalations/mine', [opinionJson('o1', 'requester', 'answered', ['accept', 'report'])]);
  on('secondopinion/inbox', [opinionJson('o2', 'candidate', 'team', ['claim', 'decline', 'report'],
    more: {'question': null, 'requires_confidentiality': true})]);
  on('secondopinion/escalations/o1', opinionJson('o1', 'requester', 'answered', ['accept', 'helpful', 'report'],
    more: {'answer': opinionAnswerJson, 'review_until': _later}));
  on('secondopinion/escalations/o2', opinionJson('o2', 'candidate', 'team', ['claim', 'decline', 'report'],
    more: {'question': null, 'requires_confidentiality': true}));
  on('secondopinion/escalations/o3', opinionJson('o3', 'helper', 'claimed', ['answer', 'release', 'report']));
  on('secondopinion/escalations/o4', opinionJson('o4', 'requester', 'expired', <String>[],
    more: {'ended_why': 'no_one_claimed'}));
  for (final id in ['o1', 'o3', 'o4']) {
    on('secondopinion/escalations/$id/audit', [{'action': 'escalated', 'actor_is_you': true, 'at': _when}]);
  }
  on('secondopinion/expert', expertJson);

  on('frontdesk/desks/mine', [deskJson('d1'), deskJson('d2', more: {'role': 'invited', 'title': 'Deep roots'})]);
  on('frontdesk/desks/d1', deskJson('d1'));
  final questions = [deskQuestionJson('fq1', 'escalated', more: {'draft_answer': 'Five centimetres.',
    'escalation_reason': 'needs_approval', 'sources': [{'ref': 'N1', 'title': 'Sampling', 'quotable': false}]}),
    deskQuestionJson('fq2', 'escalated')];
  on('frontdesk/desks/d1/questions', questions);
  on('frontdesk/desks/d1/questions/fq1', questions.first);
  on('frontdesk/asked', {'more': false, 'items': [
    {'question_id': 'aq1', 'question': 'What soil?', 'status': 'escalated', 'answered': false, 'answer': null,
      'answered_by': null, 'label': '', 'message': 'The author has your question.', 'asked_at': _when, 'slug': 'roots',
      'title': 'Deep roots'},
    {'question_id': 'aq2', 'question': 'How deep?', 'status': 'answered', 'answered': true, 'answer': 'One metre.',
      'answered_by': 'desk', 'label': 'Answered by AI from the author\'s notes', 'message': '', 'asked_at': _when,
      'slug': 'roots', 'title': 'Deep roots'}]});

  on('coldread/me', coldMeJson);
  on('coldread/invitations', [
    {'assignment_id': 'a1', 'status': 'invited', 'expires_at': _later, 'seconds_left': null, 'answer_deadline': null},
    {'assignment_id': 'a2', 'status': 'opened', 'expires_at': _later, 'seconds_left': 0, 'answer_deadline': _later}]);
  on('coldread/submissions', {'more': false, 'items': [{'id': 'cs1', 'title': 'Fungi and rain', 'status': 'open',
    'readers_wanted': 3, 'readings': 2, 'created_at': _when}]});
  on('coldread/submissions/cs1', submissionJson());

  on('paperrooms', {'more': false, 'rooms': [{'id': 'pr1', 'group_id': 'g1', 'title': 'Rain and fungi', 'year': 2024,
    'authors': ['Doe', 'Roe'], 'people': 3, 'audience': 'network', 'archived': false}]});
  on('paperrooms/open', {'rooms': [doorJson]});
  on('paperrooms/pr1', roomJson());
  on('paperrooms/pr2/door', doorJson);
  on('paperrooms/clubs', {'more': false, 'clubs': [{'id': 'pc1', 'name': 'Friday papers', 'group_name': 'Bayes club',
    'cadence': 'biweekly', 'active': true, 'is_organiser': true, 'next': {'start_at': _later, 'title': 'Old bones'}}]});
  on('paperrooms/clubs/pc1', clubJson());
  on('paperrooms/clubs/pc1/times', {'times': [{'start_at': _later, 'suits': 3, 'people': 4, 'suits_me': false}]});

  on('datafinder/requests', [dataRequestJson('dr1', 'pending', more: {'can_withdraw': true, 'group': null}),
    dataRequestJson('dr2', 'revealed', more: {'group': {'id': 'g3', 'name': 'Soil lab'}, 'conversation_group_id': 'g1'})]);
  on('datafinder/groups/g1/requests', [dataRequestJson('dr3', 'pending', more: {'can_decide': true, 'searcher': null,
    'searcher_fields': ['Biology']})]);
}
