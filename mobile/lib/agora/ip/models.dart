/// The server's answers in plain words: the Dart side of web/src/components/{seals,ipregistry,cleantitle,ledger}.
/// Answers stay as JSON maps (read with the tolerant readers in api/json_http.dart).
library;

import '../api/json_http.dart';
import '../widgets/parts.dart' show dayText;

String day(Object? iso) => dayText(date(iso));

String listWords(List<String> names) => names.length < 2 ? (names.isEmpty ? '' : names.first)
  : '${names.sublist(0, names.length - 1).join(', ')} and ${names.last}';

String who(Object? people, Object? id, [String fallback = 'Former member']) => strOrNull(obj(people)['$id']) ?? fallback;

// ---- seals -------------------------------------------------------------------------------------------------------
/// The opening rule in one sentence, from the viewer's side.
String ruleText(Json x) {
  final r = obj(x['release_policy']);
  if (x['release_policy'] == null) return 'Only you can see this seal.';
  final mine = boolean(x['is_owner']);
  final from = r['not_before'] == null ? '' : ' from ${day(r['not_before'])}';
  final recipients = [for (final p in objList(x['recipients'])) str(p['name'])];
  final to = mine && recipients.isNotEmpty ? ' Then ${listWords(recipients)} can open it.' : '';
  if (r['type'] == 'inactivity') {
    return 'Opens if ${mine ? 'you do' : '${str(x['owner_name'])} does'} not check in for ${r['inactive_days']} days.$to';
  }
  final names = [for (final p in objList(x['approvers'])) str(p['name'])];
  if (names.isEmpty) return 'Opens$from.$to';
  final k = integer(r['k']);
  final approving = r['type'] == 'k_of_n' && k > 0 && k < names.length ? '$k of ${listWords(names)} approve'
    : '${listWords(names)} ${names.length == 1 ? 'approves' : 'approve'}';
  return 'Opens when $approving${from.isEmpty ? '' : ', not before ${day(r['not_before'])}'}.$to';
}

/// What happens next, or null when nothing does.
String? nextText(Json x) {
  if (boolean(x['released'])) {
    return boolean(x['can_open']) ? 'It is open. You can get the content now.'
      : 'It is open. The proof is available to the people named in the rule.';
  }
  if (x['release_policy'] == null) return null;
  final r = obj(x['release_policy']);
  if (boolean(x['can_approve'])) {
    return '${str(x['owner_name'])} asked you to approve opening this. It stays closed until the rule is met.';
  }
  if (r['type'] == 'inactivity') {
    return x['opens_after'] == null ? null : 'Check in before ${day(x['opens_after'])}. You get a warning a week earlier.';
  }
  final approvers = objList(x['approvers']);
  if (boolean(x['is_owner']) && approvers.any((p) => boolean(p['gone']) && p['approved_at'] == null)) {
    return 'Someone who has to approve left Agora. Choose another person, or this can never open.';
  }
  final done = approvers.where((p) => p['approved_at'] != null).length;
  final need = r['type'] == 'k_of_n' && r['k'] != null ? integer(r['k']) : approvers.length;
  if (done < need) return 'Waiting for ${need - done} more ${need - done == 1 ? 'approval' : 'approvals'}.';
  return r['not_before'] == null ? null : 'It opens by itself on ${day(r['not_before'])}.';
}

String stampText(Json x) {
  final t = obj(x['timestamp']);
  final outside = obj(t['methods']).entries.where((e) => e.key != 'local_chain');
  if (boolean(t['sandbox'])) return "Agora's log, plus a test timestamp that proves nothing";
  if (outside.any((e) => e.value == 'complete')) return "Agora's log and an outside timestamp service";
  if (outside.isNotEmpty) return "Agora's log; an outside timestamp is on its way";
  return "Agora's log";
}

// ---- IP registry -------------------------------------------------------------------------------------------------
const itemLabels = {'idea': 'Idea', 'dataset': 'Dataset', 'code': 'Code', 'result': 'Result', 'model': 'Model',
  'analysis': 'Analysis'};
const visibilityLabels = {'private': 'Only the people on it', 'group': 'A group', 'public': 'Every member'};
const titleKinds = ['dataset', 'model', 'code', 'analysis'];
const _licences = {'CC-BY-4.0': 'Creative Commons Attribution', 'CC-BY-NC-4.0': 'Creative Commons, not commercial',
  'CC0-1.0': 'No conditions (CC0)', 'MIT': 'MIT License', 'Apache-2.0': 'Apache License 2.0', 'research-only': 'Research only',
  'commercial-field': 'Commercial, one field only', 'custom': 'Own terms'};

String licenceName(Object? k) => k == null || k == '' ? 'no licence given' : _licences[k] ?? '$k';

/// Percent typed by a person to basis points; null when it is not a number.
int? bps(String p) {
  final v = double.tryParse(p.trim().replaceAll(',', '.'));
  return v == null || !v.isFinite ? null : (v * 100).round();
}

String percent(Object? basisPoints) {
  final s = (integer(basisPoints) / 100).toStringAsFixed(2);
  return s.replaceAll(RegExp(r'\.?0+$'), '');
}

/// A share row being edited; `id` is null for someone without an account.
class ShareRow {
  ShareRow({this.id, required this.name, this.percent = '0', this.basis = ''});
  final String? id;
  final String name;
  String percent, basis;

  Json toJson() => {'user_id': id, 'name': id == null ? name : '', 'share_bps': bps(percent), 'basis': basis};
}

String? shareProblem(List<ShareRow> rows) {
  if (rows.isEmpty) return 'Add at least one owner.';
  if (rows.any((r) => bps(r.percent) == null || bps(r.percent)! < 0)) return 'Every share must be a number.';
  final total = rows.fold(0, (n, r) => n + bps(r.percent)!);
  return total == 10000 ? null : 'The shares add up to ${percent(total)}%. They have to make 100%.';
}

/// Someone who worked on a record.
class Named {
  Named({this.id, required this.name, this.roles = ''});
  final String? id;
  final String name;
  String roles;

  Json toJson() => {'user_id': id, 'name': id == null ? name : '',
    'roles': [for (final r in roles.split(',')) if (r.trim().isNotEmpty) r.trim()]};
}

const _work = {'idea': 'an idea', 'data': 'data work', 'code': 'code', 'writing': 'writing', 'analysis': 'analysis',
  'review': 'a review', 'funding': 'funding', 'supervision': 'supervision', 'other': 'work'};
const _seen = {'private': 'only the people on it', 'group': 'the group', 'public': 'every member'};

/// One line of the trail in plain words.
String trailText(Json line, Object? people) {
  final d = obj(line['ref']);
  final kind = str(line['kind']);
  final actor = line['actor_id'] == null ? 'Someone' : who(people, line['actor_id']);
  if (kind.startsWith('contribution:')) return '$actor logged ${_work[kind.substring(13)] ?? 'work'}';
  String share() => percent(d['share_bps']);
  return switch (kind) {
    'sealed' => line['source'] == 'vault' ? 'A vault entry was sealed' : d['terms_id'] != null ? 'The terms were sealed'
      : integer(d['version']) > 1 ? 'Version ${d['version']} was sealed' : 'The file was sealed',
    'created' || 'record_registered' => '$actor registered it',
    'cosigned' || 'contributor_confirmed' => '$actor confirmed being part of it',
    'left_list' || 'contributor_left' => '$actor took their name off',
    'version_added' => '$actor added version ${d['version']}; everyone is asked to confirm again',
    'derived_from_added' => '$actor added a source',
    'derived_from_removed' => '$actor removed a source',
    'terms_attached' => 'New terms: ${licenceName(d['licence_key'])}',
    'licence_changed' => '$actor changed the terms to ${licenceName(d['to'])}',
    'licensed' => 'Licensed to someone through a deal',
    'owners_changed' => "The shares were changed, with everyone's yes",
    'transfer' => d['to_owner'] != null ? '${who(people, d['from_owner'])} gave ${share()}% to ${who(people, d['to_owner'])}'
      : 'A share of ${share()}% changed hands',
    'visibility_changed' => '$actor changed who can see it: ${_seen['${d['to']}'] ?? 'changed'}',
    'disputed' => '$actor disputed it',
    'dispute_closed' => 'The dispute was closed',
    'dispute_unresolved' => 'The dispute process ended without an agreement',
    'objection' => '$actor objected from outside',
    _ => 'Something was changed',
  };
}

/// A change that needs several people's yes, in one or two sentences.
String changeText(Json c) {
  final p = obj(c['payload']);
  String name(Object? id) => who(c['people'], id);
  final by = name(c['proposed_by']);
  switch (str(c['kind'])) {
    case 'transfer':
      final note = str(p['note']);
      return '$by wants to give ${percent(p['share_bps'])}% to ${name(p['to_user_id'])}.${note.isEmpty ? '' : ' "$note"'}';
    case 'public':
      return '$by wants to show this page to every member. That counts as publishing and can end patent rights.';
    case 'terms':
      final field = str(p['field_of_use']), own = str(p['custom_text']);
      return '$by wants new terms: ${licenceName(p['licence_key'])}${field.isEmpty ? '' : ', for $field'}'
        '${p['expires_on'] == null ? '' : ', until ${day(p['expires_on'])}'}.${own.isEmpty ? '' : ' "$own"'}';
    default:
      return '$by wants new shares: ${[for (final o in objList(p['owners']))
        '${o['user_id'] != null ? name(o['user_id']) : str(o['name'])} ${percent(o['share_bps'])}%'].join(', ')}.';
  }
}

// ---- Clean Title -------------------------------------------------------------------------------------------------
const purposeWords = {'research': 'research', 'commercial': 'commercial use', 'redistribution': 'passing it on'};
const levelWords = {'conflict': 'Conflict', 'warning': 'Check this', 'info': 'Good to know'};

String planLine(Json r) {
  final u = obj(r['intended_use']);
  final field = str(u['field']);
  return '${purposeWords[u['purpose']] ?? u['purpose']}${field.isEmpty ? '' : ' in $field'}, ${day(u['on'])}'
    '${u['derivative'] == false ? ', unchanged' : ''}';
}

String reportAsText(Json r) => [
  'Clean Title: ${str(r['item_title'])}', 'Checked ${day(r['checked_at'])} for ${planLine(r)}', str(r['summary']), '',
  for (final f in objList(r['findings'])) ...['[${levelWords[f['severity']]}] ${str(obj(f['upstream'])['title'])}',
    str(f['message']), 'Next: ${str(f['next_step'])}', ''],
  'Declared sources',
  for (final u in objList(r['upstream'])) '- ${str(u['title'])}, ${licenceName(u['licence'])}',
  '', 'SHA-256 of the report on Agora: ${str(r['report_sha256'])}', '', str(r['statement']), ''].join('\n');

// ---- ledger ------------------------------------------------------------------------------------------------------
const workKinds = {'idea': 'Idea', 'data': 'Data', 'code': 'Code', 'writing': 'Writing', 'analysis': 'Analysis',
  'review': 'Review', 'funding': 'Funding', 'supervision': 'Supervision', 'other': 'Other'};

Json currentVersion(Json a) {
  final versions = objList(a['versions']);
  return versions.firstWhere((v) => v['version'] == a['current_version'],
    orElse: () => versions.isEmpty ? <String, Object?>{} : versions.last);
}

String agreementState(Json a) {
  final cur = currentVersion(a);
  if (a['status'] == 'ended') return 'Ended';
  if (boolean(a['my_turn'])) return 'Waiting for your signature';
  if (cur['status'] == 'proposed') {
    return '${strList(cur['signed_by']).length} of ${strList(cur['parties']).length} signed'
      '${a['active_version'] != null ? ', the signed version still counts' : ''}';
  }
  if (cur['status'] == 'draft') return a['active_version'] != null ? 'Signed, and a new version is being written' : 'Draft';
  return 'Signed by everyone';
}

String agreementNext(Json a) {
  final v = currentVersion(a);
  if (boolean(a['former_member'])) return 'You signed this while you were in the group. You keep your copy; you cannot change it any more.';
  if (a['status'] == 'ended') {
    final reason = str(a['end_reason']);
    return 'Ended by ${who(a['people'], a['ended_by'])}${a['ended_at'] == null ? '' : ' on ${day(a['ended_at'])}'}.'
      '${reason.isEmpty ? '' : ' Reason: $reason'} Nothing in it can change any more.';
  }
  if (v['status'] == 'draft') {
    if (v['returned'] == null) return 'Anyone in the group can edit this draft. When it is ready, ask everyone to sign.';
    final r = obj(v['returned']);
    final reason = str(r['reason']);
    return '${who(a['people'], r['by'])} asked for changes${reason.isEmpty ? '.' : ': "$reason"'} Edit the draft, then ask everyone to sign.';
  }
  if (v['status'] == 'proposed') {
    if (boolean(a['my_turn'])) return 'Read the text below, then sign or ask for changes.';
    final open = [for (final p in strList(v['parties'])) if (!strList(v['signed_by']).contains(p)) who(a['people'], p)];
    return 'Waiting for ${listWords(open)}. It counts once everyone has signed.'
      '${a['active_version'] != null ? ' Until then the earlier signed version counts.' : ''}';
  }
  return 'Signed by everyone and locked. To change something, start a new version; it needs every signature again.';
}
