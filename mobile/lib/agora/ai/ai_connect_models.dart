/// Connected AI apps, bots and signed skills, as the server describes them.
library;

import '../api/json_http.dart';

/// Permissions never ticked for the member (web/src/components/connectai/words.ts).
const _sensitive = {'groups.post', 'connections.read', 'requests.read', 'a2a.handshake'};

class Scope {
  Scope.fromJson(Json j)
    : scope = str(j['scope']), text = str(j['text'], str(j['label'])),
      sensitive = boolean(j['sensitive']) || _sensitive.contains(j['scope']);
  final String scope, text;
  final bool sensitive;
}

class ConnectSetup {
  ConnectSetup.fromJson(Json j)
    : url = str(j['mcp_url']), scopes = [for (final s in objList(j['scopes'])) Scope.fromJson(s)];
  final String url;
  final List<Scope> scopes;
}

class Connection {
  Connection.fromJson(Json j)
    : grantId = str(j['grant_id']), agentId = str(j['agent_id']), app = str(j['app'], 'An AI app'),
      verified = j['verified'] != false, scopes = strList(j['scopes']),
      groups = [for (final g in objList(j['groups'])) str(g['name'])],
      pendingDrafts = integer(j['pending_drafts']), connectedAt = date(j['connected_at']),
      lastUsedAt = date(j['last_used_at']);

  final String grantId, agentId, app;
  final bool verified;
  final List<String> scopes, groups;
  final int pendingDrafts;
  final DateTime? connectedAt, lastUsedAt;
}

/// One of my groups and what one connected AI may do there.
class AgentGroup {
  AgentGroup.fromJson(Json j)
    : id = str(j['group_id']), name = str(j['name']), allowed = strList(j['allowed']),
      granted = strList(j['granted']).toSet(), needsPermission = strList(j['needs_permission']),
      note = str(j['note']);

  final String id, name, note;
  final List<String> allowed, needsPermission;
  final Set<String> granted;
}

/// An AI app of a member that may use a group (for the group's page).
class GroupAgentGrant {
  GroupAgentGrant.fromJson(Json j)
    : id = str(j['id']), agentName = str(j['agent_name'], 'An AI app'), ownerName = str(j['owner_name'], 'a member'),
      scopes = strList(j['scopes']);
  final String id, agentName, ownerName;
  final List<String> scopes;
}

class SettingField {
  SettingField.fromJson(Json j)
    : key = str(j['key']), label = str(j['label']), help = str(j['help']), type = str(j['type'], 'text'),
      defaultValue = j['default'], maxLength = j['max_length'] is int ? j['max_length'] as int : null,
      options = [for (final o in objList(j['options'])) (value: o['value'], label: str(o['label']))];

  final String key, label, help, type;
  final Object? defaultValue;
  final int? maxLength;
  final List<({Object? value, String label})> options;

  /// The value as typed in a form: bool for a switch, text otherwise (lists one per line).
  Object shown(Object? v) {
    final value = v ?? defaultValue;
    if (type == 'boolean') return value == true;
    if (type == 'list') return value is List ? value.join('\n') : '';
    return value == null ? '' : '$value';
  }

  /// The API value of what was typed; null: back to the default.
  Object? parsed(Object typed) {
    if (type == 'boolean') return typed == true;
    final s = '$typed'.trim();
    if (type == 'list') {
      final items = [for (final x in s.split(RegExp(r'[\n,]'))) if (x.trim().isNotEmpty) x.trim()];
      return items.isEmpty ? null : items;
    }
    if (s.isEmpty) return null;
    if (type == 'choice') {
      for (final o in options) {
        if ('${o.value}' == s) return o.value;
      }
    }
    return s;
  }
}

/// Only what the member changed.
Map<String, Object?> changedSettings(List<SettingField> fields, Map<String, Object> before, Map<String, Object> after) => {
  for (final f in fields)
    if (after[f.key] != before[f.key]) f.key: f.parsed(after[f.key] ?? ''),
};

/// A bot, from the directory or installed in a group (then with its settings).
class Bot {
  Bot.fromJson(Json j)
    : id = str(j['id']), name = str(j['name'], 'Bot'), handle = str(j['handle']),
      description = str(j['description']), label = str(j['label']),
      reviewLabel = obj(j['review'])['state'] == 'agora' ? '' : str(obj(j['review'])['label']),
      active = str(j['status'], 'active') == 'active', statusLabel = str(j['status_label'], 'Off'),
      sees = strList(obj(j['permissions'])['sees']), does = strList(obj(j['permissions'])['does']),
      warning = strOrNull(obj(j['permissions'])['warning']),
      help = [for (final h in objList(j['help'])) (command: str(h['command']), text: str(h['text']))],
      commands = [if (j['commands'] is List) for (final c in j['commands'] as List<Object?>)
        '/${(c is Map ? str(c['name'] ?? c['command']) : str(c)).replaceFirst(RegExp('^/'), '')}'],
      fields = [for (final f in objList(j['settings_schema'])) SettingField.fromJson(f)],
      config = obj(j['config']),
      configLabels = [for (final c in objList(j['config_labels'])) (label: str(c['label']), value: str(c['value']))],
      installedBy = strOrNull(j['installed_by']),
      canManage = j['can_manage'] is bool ? j['can_manage'] as bool : null,
      paused = strOrNull(j['paused']), shadowed = strList(j['shadowed_commands']),
      sharesAll = boolean(j['shares_all_messages']), mineShared = boolean(j['my_messages_shared']);

  final String id, name, handle, description, label, reviewLabel, statusLabel;
  final bool active, sharesAll, mineShared;
  final bool? canManage;
  final List<String> sees, does, commands, shadowed;
  final List<({String command, String text})> help;
  final List<SettingField> fields;
  final Json config;
  final List<({String label, String value})> configLabels;
  final String? warning, installedBy, paused;
}

class Skill {
  Skill.fromJson(Json j)
    : id = str(j['version_id']), name = str(j['name']), version = integer(j['version']),
      description = str(j['description']), changes = str(j['changes']), status = str(j['status']),
      authorName = str(obj(j['author'])['name'], 'a member'), authorId = str(obj(j['author'])['id']),
      mine = boolean(j['mine']),
      testsPassed = integer(obj(j['tests'])['passed']), endorsements = integer(j['endorsements']),
      withdrawn = j['withdrawn'] is Map
        ? [str(obj(j['withdrawn'])['why']), str(obj(j['withdrawn'])['reason'])].where((s) => s.isNotEmpty).join(' Reason: ')
        : null,
      signers = [for (final s in objList(j['signers'])) (name: str(s['name']), kind: str(s['kind']))],
      instructions = strOrNull(obj(j['content'])['instructions']),
      tools = [for (final t in objList(obj(j['content'])['tools']))
        [str(t['name']), str(t['description'])].where((s) => s.isNotEmpty).join(': ')],
      tests = [for (final t in objList(obj(j['content'])['tests'])) (name: str(t['name']), input: str(t['input']))],
      findings = [for (final f in objList(obj(j['scan'])['findings'])) '${str(f['where'])}: ${str(f['why'])}'],
      installable = str(j['status']) == 'published' && (j['verification'] == null || boolean(obj(j['verification'])['ok'])),
      problem = str(j['status']) == 'published' && j['verification'] is Map && !boolean(obj(j['verification'])['ok'])
        ? str(obj(j['verification'])['why']) : null,
      latestId = strOrNull(j['latest_version_id']),
      versions = [for (final v in objList(j['versions'])) (id: str(v['version_id']), version: integer(v['version']))];

  final String id, name, description, changes, status, authorName, authorId;
  final int version, testsPassed, endorsements;
  final bool mine, installable;
  final String? withdrawn, instructions, problem, latestId;
  final List<({String name, String kind})> signers;
  final List<({String name, String input})> tests;
  final List<String> tools, findings;
  final List<({String id, int version})> versions;

  String get statusWords => switch (status) {
    'draft' => 'Draft, only you see it', 'revoked' => 'Withdrawn', _ => 'Signed and tested' };

  String get facts => [
    mine ? 'By you' : 'By $authorName', 'version $version',
    if (status == 'published') '$testsPassed ${testsPassed == 1 ? 'test' : 'tests'} passed',
    if (endorsements > 0) '$endorsements ${endorsements == 1 ? 'endorsement' : 'endorsements'}',
  ].join(' · ');
}

/// Where a skill can be installed: a group I run or my assistant.
class SkillPlace {
  SkillPlace.fromJson(Json j) : kind = str(j['kind']), id = str(j['id']), name = str(j['name']);
  final String kind, id, name;
  String get key => '$kind:$id';
  String get title => kind == 'agent' ? '$name, your assistant' : name;
}

class SkillInstall {
  SkillInstall.fromJson(Json j)
    : id = str(j['install_id']), versionId = str(j['version_id']), name = str(j['name']),
      version = integer(j['version']), status = str(j['status'], 'ok'), why = str(j['why']),
      target = SkillPlace.fromJson(obj(j['target'])), canManage = boolean(j['can_manage']),
      updateVersion = j['update'] is Map ? integer(obj(j['update'])['version']) : null,
      updateChanges = str(obj(j['update'])['changes']);

  final String id, versionId, name, status, why, updateChanges;
  final int version;
  final int? updateVersion;
  final SkillPlace target;
  final bool canManage;

  String get statusWords => switch (status) {
    'ok' => 'In use', 'withdrawn' => 'Withdrawn', 'paused' => 'Paused', _ => 'Not in use' };
}
