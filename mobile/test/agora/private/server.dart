/// A server that answers like the real one: the fixtures are real answers of the routers to the bodies the phone sends.
library;

import 'dart:convert';
import 'dart:io';

import '../fake_http.dart';

Object? fixture(String name) => jsonDecode(File('test/agora/private/fixtures/$name.json').readAsStringSync());

Map<String, Object?> one(String name) => (fixture(name) as Map).cast<String, Object?>();
Map<String, Object?> firstOf(String name) => ((fixture(name) as List).first as Map).cast<String, Object?>();

const modules = ['outsideear', 'anomaly', 'handover', 'humanhand', 'ftlabs'];

class Ids {
  final ear = one('ear_conversation')['id'] as String;
  final entry = one('anomaly_entry')['id'] as String;
  final match = one('anomaly_match_introduced')['match_id'] as String;
  final interview = one('handover_draft')['id'] as String;
  final group = one('handover_draft')['group_id'] as String;
  final record = one('hh_record_draft')['id'] as String;
  final project = one('ft_requested')['id'] as String;
}

final ids = Ids();

FakeBackend privateServer() {
  final fake = FakeBackend();
  void get(String path, Object? body) => fake.on('GET $path', body);
  get('/v1/features', {'modules': {for (final m in modules) m: 'labs'}});
  get('/v1/profile/me', {'user_id': 'u1', 'display_name': 'Ada Byron'});
  get('/v1/profile/persona', fixture('persona'));
  get('/v1/groups', [{'id': ids.group, 'name': 'Soil lab', 'my_role': 'admin'}]);
  get('/v1/groups/${ids.group}', {'id': ids.group, 'name': 'Soil lab', 'my_role': 'admin'});
  get('/v1/groups/${ids.group}/members', [{'user_id': 'u2', 'display_name': 'Lee Leaver', 'role': 'member'}]);
  get('/v1/search', {'results': [{'type': 'people', 'id': 'u9', 'title': 'Big Boss', 'snippet': 'Soil'}]});

  get('/v1/outsideear/resources', fixture('ear_resources'));
  get('/v1/outsideear/requests', fixture('ear_requests'));
  get('/v1/outsideear/conversations', fixture('ear_conversations'));
  get('/v1/outsideear/conversations/${ids.ear}', fixture('ear_conversation'));
  get('/v1/outsideear/adviser/me', fixture('ear_adviser'));
  get('/v1/outsideear/offers', fixture('ear_offers'));

  get('/v1/anomaly/options', fixture('anomaly_options'));
  get('/v1/anomaly/entries', fixture('anomaly_entries'));
  get('/v1/anomaly/entries/${ids.entry}', fixture('anomaly_entry'));
  get('/v1/anomaly/matches', fixture('anomaly_matches'));
  get('/v1/anomaly/matches/${ids.match}', fixture('anomaly_match_introduced'));

  get('/v1/handover/interviews', fixture('handover_mine'));
  get('/v1/handover/interviews/${ids.interview}', fixture('handover_draft'));
  get('/v1/handover/groups/${ids.group}/handovers', fixture('handover_documents'));
  get('/v1/handover/groups/${ids.group}/stalled', fixture('handover_projects'));
  get('/v1/handover/offers', fixture('handover_offers_terms'));
  get('/v1/handover/board', fixture('handover_board'));

  get('/v1/humanhand/records', fixture('hh_list'));
  get('/v1/humanhand/records/${ids.record}', fixture('hh_record_draft'));
  get('/v1/humanhand/categories', fixture('hh_categories'));
  get('/v1/humanhand/pickables', fixture('hh_pickables'));

  get('/v1/ftlabs/options', fixture('ft_options'));
  get('/v1/ftlabs/labs', fixture('ft_labs'));
  get('/v1/ftlabs/engagements', fixture('ft_mine'));
  get('/v1/ftlabs/my-sources', [{'id': 's1', 'name': 'Field notes', 'status': 'active', 'group_name': 'Soil lab',
    'engagement_status': 'agreed'}]);
  get('/v1/ftlabs/engagements/${ids.project}', fixture('ft_requested'));
  return fake;
}

/// A project at the stage where the group decides about a model.
Map<String, Object?> trainedProject({required bool exam, bool ready = true, bool agree = false}) => {
  ...one('ft_requested'), 'status': agree ? 'scoped' : 'trained', 'base_model': 'open-8b',
  'acceptance': {'mode': exam ? 'exam' : 'manual', 'threshold': 0.8},
  'ready_to_accept': ready ? ['j1'] : <String>[],
  'jobs': agree ? <Object>[] : [{'id': 'j1', 'status': 'succeeded', 'progress': 100, 'practice': true,
    'spec': {'base_model': 'open-8b'}, 'result': {'weights_sha256': 'abc', 'metrics': {
      'eval_loss_before': 2.0, 'eval_loss_after': 1.0}}}],
  'terms': {'version': 2, 'base_model': 'open-8b', 'training_location': 'agora_managed', 'plan_note': 'Two weeks.',
    'sha256': 'terms-1', 'agreed': !agree, 'questions': 12, 'proposed_by': 'Eli Expert', 'price_minor': 0,
    'currency': 'USD', 'acceptance': {'mode': exam ? 'exam' : 'manual', 'threshold': 0.8}},
  'milestones': [{'title': 'First run', 'due': '2027-01-05', 'done': false}],
  'you_can': {'is_group_admin': true, 'is_member': true, 'agree': agree, 'decide': !agree, 'end': true},
};
