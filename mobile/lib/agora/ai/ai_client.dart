/// The AI routes of Agora's API: the built-in assistant, connected AI apps, bots and signed skills.
library;

import '../api/json_http.dart';
import '../services.dart';
import 'package:flutter/widgets.dart' show BuildContext;
import 'ai_connect_models.dart';
import 'ai_models.dart';

export 'ai_connect_models.dart';
export 'ai_models.dart';

/// The client of the signed-in member.
AiClient aiOf(BuildContext context) => AiClient(AgoraScope.of(context).agora.http);

class AiClient {
  const AiClient(this.http);

  final JsonHttp http;

  static const _a = '/v1/agents';
  static const _b = '/v1/byoagent';
  static const _bots = '/v1/bots';
  static const _s = '/v1/signedskills';

  static String _e(String id) => Uri.encodeComponent(id);

  Future<List<T>> _list<T>(String path, T Function(Json) from, [Map<String, Object?>? query]) async =>
    [for (final j in objList(await http.get(path, query: query))) from(j)];

  // ---- approvals ----

  /// Drafts from the built-in assistant and from connected AI apps as one list, newest first. A part that is
  /// switched off (404) is left out.
  Future<List<Approval>> approvals({required bool pending}) async {
    Object? missing;
    var answered = false;
    Future<List<Json>> part(String path, String status) async {
      try {
        final rows = objList(await http.get(path, query: {'status': status}));
        answered = true;
        return rows;
      } on AgoraApiException catch (e) {
        if (e.statusCode != 404) rethrow;
        missing = e;
        return const [];
      }
    }
    final [own, ...outside] = await Future.wait([
      part('$_a/approvals', pending ? 'pending' : 'all'),
      for (final s in pending ? const ['pending'] : const ['approved', 'rejected']) part('$_b/approvals', s),
    ]);
    if (!answered) throw missing!;
    final byId = <String, Approval>{
      for (final j in outside.expand((x) => x)) str(j['id']): Approval.fromJson(j, external: true),
    };
    for (final j in own) {
      final id = str(j['id']);
      byId[id] = Approval.fromJson(j, extra: byId[id]);
    }
    return byId.values.where((a) => a.pending == pending).toList()
      ..sort((a, b) => (b.createdAt ?? DateTime(0)).compareTo(a.createdAt ?? DateTime(0)));
  }

  Future<void> approve(Approval a, {String? text}) =>
    http.post('${a.external ? _b : _a}/approvals/${_e(a.id)}/approve', body: {'text': ?text});

  Future<void> reject(Approval a) =>
    http.post('${a.external ? _b : _a}/approvals/${_e(a.id)}/reject', body: <String, Object?>{});

  // ---- my AI ----

  Future<AiOverview> overview() async => AiOverview.fromJson(obj(await http.get('$_a/overview')));
  Future<AiSettings> settings() async => AiSettings.fromJson(obj(await http.get('$_a/settings')));
  Future<AiSettings> saveSettings(Json changes) async =>
    AiSettings.fromJson(obj(await http.put('$_a/settings', body: changes)));
  Future<List<Activity>> activity() => _list('$_a/audit', Activity.fromJson);

  Future<void> setUpAssistant(String name) => http.post('$_a/personal', body: {if (name.isNotEmpty) 'name': name});
  Future<void> renameAssistant(String name) => http.patch('$_a/personal', body: {'name': name});
  Future<void> removeAssistant() => http.delete('$_a/personal');

  Future<Brief> writeBrief(String period) async =>
    Brief.fromJson(obj(await http.post('$_a/personal/brief', body: {'period': period})));
  Future<List<Brief>> briefs() => _list('$_a/personal/briefs', Brief.fromJson);
  Future<Brief> brief(String id) async => Brief.fromJson(obj(await http.get('$_a/personal/briefs/${_e(id)}')));
  Future<void> deleteBrief(String id) => http.delete('$_a/personal/briefs/${_e(id)}');

  Future<List<Named>> draftGroups() =>
    _list('$_a/personal/draft-groups', (j) => Named(str(j['id']), str(j['name'])));
  Future<List<Named>> connections() =>
    _list('/v1/requests/connections', (j) => Named(str(j['user_id']), str(j['display_name'], 'A member')));
  Future<void> draft({required String kind, required String instructions, String? groupId, String? topic,
      String? personId}) =>
    http.post('$_a/personal/drafts', body: {'kind': kind, 'instructions': instructions, 'group_id': ?groupId,
      if (topic != null && topic.isNotEmpty) 'topic': topic, 'target_user_id': ?personId});

  Future<List<Named>> suggestions() => _list('$_a/personal/suggestions',
    (j) => Named(str(j['user_id']), str(j['name'], 'A member'), str(j['why'])));

  Future<List<Named>> prescreenPeople(String q) => _list('$_a/prescreen/candidates',
    (j) => Named(str(j['user_id']), str(j['name']), str(j['agent_name'])), {'q': q});
  Future<Prescreen> startPrescreen(String userId) async =>
    Prescreen.fromJson(obj(await http.post('$_a/prescreen', body: {'other_user_id': userId})));
  Future<List<Prescreen>> prescreens() => _list('$_a/prescreens', Prescreen.fromJson);
  Future<Prescreen> prescreen(String id) async =>
    Prescreen.fromJson(obj(await http.get('$_a/prescreen/${_e(id)}')));

  // ---- study rooms ----

  Future<List<RoomInvite>> roomInvites() => _list('$_a/rooms/invites', RoomInvite.fromJson);
  Future<List<Room>> rooms() => _list('$_a/rooms', Room.fromJson);
  Future<Room> room(String id) async => Room.fromJson(obj(await http.get('$_a/rooms/${_e(id)}')));
  Future<List<Named>> roomPeople(String q) => _list('$_a/rooms/candidates',
    (j) => Named(str(j['user_id']), str(j['name']), str(j['agent_name'])), {'q': q});
  Future<Room> createRoom({required String name, required String question, required List<String> userIds,
      required bool includeMine, required int maxRounds}) async =>
    Room.fromJson(obj(await http.post('$_a/rooms', body: {'name': name, 'question': question, 'user_ids': userIds,
      'include_mine': includeMine, 'max_rounds': maxRounds})));
  /// [answer] is `accept`, `decline` or `leave`.
  Future<void> answerRoom(String id, String answer) => http.post('$_a/rooms/${_e(id)}/$answer');
  Future<void> runRoom(String id, int rounds) => http.post('$_a/rooms/${_e(id)}/run', body: {'rounds': rounds});

  // ---- group assistant ----

  Future<GroupAssistantState> assistant(String groupId) async =>
    GroupAssistantState.fromJson(obj(await http.get('$_a/groups/${_e(groupId)}/assistant')));
  Future<GroupAssistantState> setAssistant(String groupId, bool enabled) async => GroupAssistantState.fromJson(
    obj(await http.post('$_a/groups/${_e(groupId)}/assistant', body: {'enabled': enabled})));

  // ---- connected AI apps ----

  Future<ConnectSetup> connectSetup() async => ConnectSetup.fromJson(obj(await http.get('$_b/setup')));
  Future<List<Connection>> connected() => _list('$_b/connections', Connection.fromJson);
  Future<void> setPermissions(String grantId, List<String> scopes) =>
    http.patch('$_b/connections/${_e(grantId)}', body: {'scopes': scopes});
  Future<void> disconnect(String grantId) => http.delete('$_b/connections/${_e(grantId)}');

  List<AgentGroup> _groups(Object? body) => [for (final g in objList(obj(body)['groups'])) AgentGroup.fromJson(g)];
  Future<List<AgentGroup>> agentGroups(String agentId) async =>
    _groups(await http.get('$_b/agents/${_e(agentId)}/groups'));
  Future<List<AgentGroup>> saveAgentGroups(String agentId, Map<String, List<String>> groups) async =>
    _groups(await http.put('$_b/agents/${_e(agentId)}/groups', body: {'groups': [
      for (final e in groups.entries) {'group_id': e.key, 'scopes': e.value}]}));
  Future<List<Activity>> appActivity(String agentId) =>
    _list('$_b/audit', Activity.fromJson, {'agent_id': agentId});
  Future<({String plan, int calls, bool metered, int perDay})> appUsage() async {
    final j = obj(await http.get('$_b/usage'));
    return (plan: str(obj(j['limits'])['label'], 'Free'), calls: integer(j['calls']), metered: boolean(j['metered']),
      perDay: integer(obj(j['limits'])['owner_per_day']));
  }
  Future<List<GroupAgentGrant>> groupAgents(String groupId) =>
    _list('$_b/groups/${_e(groupId)}/agent-grants', GroupAgentGrant.fromJson);
  Future<void> removeGroupAgent(String groupId, String grantId) =>
    http.delete('$_b/groups/${_e(groupId)}/agent-grants/${_e(grantId)}');

  // ---- bots ----

  Future<List<Bot>> botDirectory() => _list('$_bots/directory', Bot.fromJson);
  Future<List<Bot>> groupBots(String groupId) => _list('$_bots/groups/${_e(groupId)}', Bot.fromJson);
  Future<void> installBot(String groupId, String botId, Json config) =>
    http.post('$_bots/groups/${_e(groupId)}', body: {'bot_id': botId, 'config': config});
  Future<void> configureBot(String groupId, String botId, Json changes) =>
    http.patch('$_bots/groups/${_e(groupId)}/${_e(botId)}', body: {'config': changes});
  Future<void> removeBot(String groupId, String botId) => http.delete('$_bots/groups/${_e(groupId)}/${_e(botId)}');
  Future<void> shareWithBot(String groupId, String botId, bool allow) =>
    http.post('$_bots/groups/${_e(groupId)}/${_e(botId)}/sharing', body: {'allow': allow});

  // ---- signed skills ----

  Future<List<Skill>> skills({String q = '', int offset = 0}) => _list('$_s/skills', Skill.fromJson,
    {if (q.isNotEmpty) 'q': q, if (offset > 0) 'offset': offset});
  Future<List<Skill>> mySkills() => _list('$_s/skills/mine', Skill.fromJson);
  Future<Skill> skill(String versionId) async => Skill.fromJson(obj(await http.get('$_s/versions/${_e(versionId)}')));
  Future<List<SkillPlace>> skillPlaces() => _list('$_s/targets', SkillPlace.fromJson);
  Future<List<SkillInstall>> installs() => _list('$_s/installs', SkillInstall.fromJson);
  Future<void> installSkill(String versionId, SkillPlace place) => http.post(
    '$_s/versions/${_e(versionId)}/install', body: {'target_kind': place.kind, 'target_id': place.id});
  Future<void> updateSkill(String installId) => http.post('$_s/installs/${_e(installId)}/update');
  Future<void> uninstallSkill(String installId) => http.delete('$_s/installs/${_e(installId)}');
}
