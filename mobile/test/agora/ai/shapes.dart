/// Answers captured from the real server routes (services/agora/modules/{agents,byoagent,bots,signedskills}),
/// with ids renamed and AI text shortened. The phone's screens are tested against these shapes.
library;

import 'dart:convert';
import 'dart:io';

import '../fake_http.dart';

final Map<String, Object?> _shapes =
  (jsonDecode(File('test/agora/ai/server_shapes.json').readAsStringSync()) as Map).cast<String, Object?>();

/// The body of one captured answer.
dynamic shape(String name) => (_shapes[name]! as Map)['body'];

String _id(Object? o) => o! as String;

final String groupId = _id(shape('assistant')['group_id']);
final String roomId = _id(shape('room')['group_id']);
final String appAgentId = _id(shape('connections')[0]['agent_id']);
final String grantId = _id(shape('connections')[0]['grant_id']);
final String skillVersionId = _id(shape('skill')['version_id']);
final String botId = _id(shape('group_bots')[1]['id']);

/// A server with something on every AI screen. [group] is the group id the group screens use.
FakeBackend aiBackend({String? group, FakeBackend? into}) {
  final fake = into ?? FakeBackend();
  final g = group ?? groupId;
  void on(String path, Object? body) => fake.on('GET /v1$path', body);
  fake.on('GET /v1/features', {'modules': {for (final m in ['agents', 'byoagent', 'bots', 'signedskills']) m: 'labs'}});
  on('/agents/approvals', [shape('approvals')[0]]);
  on('/byoagent/approvals', <Object>[]);
  on('/agents/overview', shape('overview'));
  on('/agents/settings', shape('settings'));
  on('/agents/audit', shape('audit'));
  on('/agents/personal/briefs', [{'id': 'br1', 'period': 'weekly', 'groups': 1,
    'created_at': '2026-12-20T10:00:00+00:00', 'label': '[AI]', 'preview': 'Soil samples'}]);
  on('/agents/personal/briefs/br1', {'id': 'br1', 'period': 'weekly', 'groups': 1,
    'created_at': '2026-12-20T10:00:00+00:00', 'label': '[AI]', 'brief': 'Your group agreed to sample again.'});
  on('/agents/personal/draft-groups', shape('draft_groups'));
  on('/agents/prescreens', [{'id': 'ps1', 'status': 'done', 'with_name': 'Bob Reyes'}]);
  on('/agents/prescreen/ps1', {'id': 'ps1', 'status': 'done', 'with_name': 'Bob Reyes', 'error': null,
    'turns': [{'agent_id': 'a', 'speaker': 'mine', 'text': 'We study soil.'}],
    'report': {'worth_it': true, 'text': 'You both work on soil.'}});
  on('/agents/prescreen/candidates', shape('room_candidates'));
  on('/agents/rooms', shape('rooms'));
  on('/agents/rooms/invites', shape('invites'));
  on('/agents/rooms/candidates', shape('room_candidates'));
  on('/agents/rooms/$roomId', shape('room'));
  on('/agents/groups/$g/assistant', shape('assistant'));
  on('/requests/connections', [{'user_id': 'u5', 'display_name': 'Dana Kim'}]);
  on('/byoagent/setup', shape('setup'));
  on('/byoagent/connections', shape('connections'));
  on('/byoagent/usage', shape('byo_usage'));
  on('/byoagent/audit', shape('byo_audit'));
  on('/byoagent/agents/$appAgentId/groups', shape('agent_groups'));
  on('/byoagent/groups/$g/agent-grants', shape('group_grants'));
  on('/bots/directory', shape('bot_dir'));
  on('/bots/groups/$g', shape('group_bots'));
  on('/signedskills/skills', shape('skills'));
  on('/signedskills/skills/mine', <Object>[]);
  on('/signedskills/versions/$skillVersionId', shape('skill'));
  on('/signedskills/targets', shape('places'));
  on('/signedskills/installs', shape('installs'));
  return fake;
}
