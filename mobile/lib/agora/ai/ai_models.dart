/// What the AI screens read from `/v1/agents`, `/v1/byoagent`, `/v1/bots` and `/v1/signedskills`.
library;

import '../api/json_http.dart';

/// Profile field names in words (web/src/lib/api/agents.ts `FIELD_WORDS`).
const _fieldWords = {
  'display_name': 'your name', 'bio': 'about you', 'fields': 'research fields', 'methods': 'methods',
  'topics': 'topics', 'career_stage': 'career stage', 'goals': 'goals', 'languages': 'languages',
  'timezone': 'time zone', 'open_questions': 'open questions', 'availability': 'availability',
};

String fieldWords(List<String> keys) =>
  [for (final k in keys) _fieldWords[k] ?? k.replaceAll('_', ' ')].join(', ');

/// The label on AI-written text: the server's, without brackets.
String aiLabel(Object? v) {
  final s = str(v).replaceAll(RegExp(r'[\[\]]'), '').trim();
  return s.isEmpty ? 'AI' : s;
}

/// A draft an AI wrote that waits for the member (the shared approval view).
class Approval {
  Approval.fromJson(Json j, {this.external = false, Approval? extra})
    : id = str(j['id']), action = str(j['action']),
      actionLabel = str(j['action_label'], 'Do something for you'), status = str(j['status']),
      text = strOrNull(j['text']), editable = boolean(j['editable']),
      targetKind = strOrNull(obj(j['target'])['kind']), targetName = strOrNull(obj(j['target'])['name']),
      topic = strOrNull(obj(j['target'])['topic']),
      agentName = str(obj(j['agent'])['name'], 'Your AI'),
      agentExternal = boolean(obj(j['agent'])['is_external']),
      createdAt = date(j['created_at']), expiresAt = date(j['expires_at']),
      failReason = strOrNull(j['fail_reason']),
      questionId = obj(j['context'])['kind'] == 'question' ? strOrNull(obj(j['context'])['id']) : extra?.questionId,
      contextTitle = strOrNull(obj(j['context'])['title']) ?? extra?.contextTitle;

  final String id, action, actionLabel, status, agentName;
  final String? text, targetKind, targetName, topic, failReason, questionId, contextTitle;
  final bool editable, agentExternal;
  final DateTime? createdAt, expiresAt;

  /// Only in the connected-AI list: decide it there.
  final bool external;

  bool get pending => status == 'pending';

  /// Where an approved draft goes, in words.
  String get destination {
    final name = targetName;
    if (name == null) return action == 'home_post' ? 'Your Home feed' : '';
    if (targetKind == 'person') return name;
    final t = topic;
    return t == null || t.isEmpty ? name : '$name, topic “$t”';
  }

  String get statusWords => switch (status) {
    'approved' => 'Approved', 'rejected' => 'Rejected', 'expired' => 'Expired', _ => 'Waiting for you' };
}

class PlainUsage {
  PlainUsage.fromJson(Json j)
    : text = str(j['text']), todayPercent = integer(j['today_percent']), monthPercent = integer(j['month_percent']),
      todayRequests = integer(j['today_requests']), resetsAt = date(j['resets_at']);

  final String text;
  final int todayPercent, monthPercent, todayRequests;
  final DateTime? resetsAt;
}

class AiOverview {
  AiOverview.fromJson(Json j)
    : optIn = boolean(j['ai_opt_in']),
      assistantName = j['personal_agent'] is Map ? str(obj(j['personal_agent'])['name'], 'My assistant') : null,
      pendingApprovals = integer(j['pending_approvals']), roomInvites = integer(j['room_invites']),
      usage = PlainUsage.fromJson(obj(j['usage']));

  final bool optIn;
  final String? assistantName;
  final int pendingApprovals, roomInvites;
  final PlainUsage usage;
}

class TierChoice {
  TierChoice.fromJson(Json j) : key = str(j['key']), label = str(j['label']), tier = str(j['tier'], 'standard');
  final String key, label, tier;
}

class AiSettings {
  AiSettings.fromJson(Json j)
    : optIn = boolean(j['ai_opt_in']), allowPrescreen = boolean(j['allow_prescreen']),
      allowRooms = boolean(j['allow_rooms']), sharedFields = strList(j['shared_fields']),
      tiers = {for (final e in obj(j['tiers']).entries) e.key: '${e.value}'},
      tierChoices = [for (final t in objList(j['tier_choices'])) TierChoice.fromJson(t)];

  final bool optIn, allowPrescreen, allowRooms;
  final List<String> sharedFields;
  final Map<String, String> tiers;
  final List<TierChoice> tierChoices;
}

class Brief {
  Brief.fromJson(Json j)
    : id = strOrNull(j['id']), period = str(j['period']), text = str(j['brief']), createdAt = date(j['created_at']);

  /// Null: there was nothing new to summarise.
  final String? id;
  final String period, text;
  final DateTime? createdAt;

  String get title => period == 'daily' ? 'Daily brief' : 'Weekly brief';
}

/// An item picked by name (a group, a person, a place for a skill).
class Named {
  const Named(this.id, this.name, [this.note = '']);
  final String id, name, note;
}

class Activity {
  Activity.fromJson(Json j)
    : label = str(j['action_label'] ?? j['label'], 'Used Agora'), agent = strOrNull(j['agent_name']),
      group = strOrNull(j['group_name']), at = date(j['at']), action = str(j['action']), outcome = str(j['outcome']);

  final String label, action, outcome;
  final String? agent, group;
  final DateTime? at;
}

class Prescreen {
  Prescreen.fromJson(Json j)
    : id = str(j['id']), status = str(j['status']), error = strOrNull(j['error']),
      withName = str(j['with_name'], 'A member'),
      turns = [for (final t in objList(j['turns'])) (mine: t['speaker'] == 'mine', text: str(t['text']))],
      report = strOrNull(obj(j['report'])['text']),
      worthIt = obj(j['report'])['worth_it'] is bool ? obj(j['report'])['worth_it'] as bool : null;

  final String id, status, withName;
  final String? error, report;
  final bool? worthIt;
  final List<({bool mine, String text})> turns;
}

class RoomInvite {
  RoomInvite.fromJson(Json j)
    : roomId = str(j['group_id']), name = str(j['name']), question = str(j['question']),
      invitedBy = str(j['invited_by']), agentName = str(j['agent_name'], 'your assistant'),
      maxRounds = integer(j['max_rounds']), shares = strList(j['shares']);

  final String roomId, name, question, invitedBy, agentName;
  final int maxRounds;
  final List<String> shares;
}

const seatWords = {'invited': 'Asked, waiting', 'joined': 'Joined', 'declined': 'Declined', 'left': 'Left'};

class Room {
  Room.fromJson(Json j)
    : id = str(j['group_id']), name = str(j['name']), question = str(j['question']), status = str(j['status']),
      error = strOrNull(j['error']), roundsDone = integer(j['rounds_done']), maxRounds = integer(j['max_rounds']),
      summary = str(j['summary']), createdByMe = boolean(j['created_by_me']), canRun = boolean(j['can_run']),
      waitReason = strOrNull(j['wait_reason']), mySeat = strOrNull(j['my_seat']),
      seats = [for (final s in objList(j['seats']))
        (agent: str(s['agent_name']), owner: str(s['owner_name']), status: str(s['status']))],
      turns = [for (final t in objList(j['turns']))
        (round: integer(t['round']), agent: str(t['agent_name']), text: str(t['text']))];

  final String id, name, question, status, summary;
  final String? error, waitReason, mySeat;
  final int roundsDone, maxRounds;
  final bool createdByMe, canRun;
  final List<({String agent, String owner, String status})> seats;
  final List<({int round, String agent, String text})> turns;

  String get stateWords => status == 'done' ? 'Finished' : status == 'running' ? 'Running' : 'Open';
}

class GroupAssistantState {
  GroupAssistantState.fromJson(Json j)
    : enabled = boolean(j['enabled']), working = boolean(j['working']), reason = strOrNull(j['reason']),
      policy = str(j['ai_policy']), canManage = boolean(j['can_manage']), readsNote = str(j['reads_note']),
      replies = str(j['replies'], 'none'), repliesNote = str(j['replies_note']), aiSince = date(j['ai_since']),
      myOptIn = boolean(j['my_ai_opt_in']),
      commands = [for (final c in objList(j['commands']))
        if (str(c['command']).isNotEmpty) (command: str(c['command']), label: str(c['label']))],
      skills = [for (final s in objList(j['skills'])) str(s['name'])],
      usage = j['usage'] is Map ? PlainUsage.fromJson(obj(j['usage'])) : null;

  final bool enabled, working, canManage, myOptIn;
  final String? reason;
  final String policy, readsNote, replies, repliesNote;
  final DateTime? aiSince;
  final List<({String command, String label})> commands;
  final List<String> skills;
  final PlainUsage? usage;
}
