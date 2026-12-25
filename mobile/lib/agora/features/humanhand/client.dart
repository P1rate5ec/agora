/// Human Hand Record over `/v1/humanhand` (services/agora/modules/humanhand/router.py). People and evidence are chosen
/// by name; ids stay inside.
library;

import 'dart:typed_data';

import '../../api/json_http.dart';

const _v = '/v1/humanhand';
String _e(String id) => Uri.encodeComponent(id);
String _rec(String id) => '$_v/records/${_e(id)}';

const caution = 'Evidence only. Not legal advice, not a patent and not a copyright registration. Who counts as an inventor or author is decided by a patent professional, a court or a journal, not by Agora. A record may be disclosed in legal proceedings.';

class Contribution {
  Contribution.fromJson(Json j)
    : id = str(j['id']), categoryLabel = str(j['category_label']), name = str(j['name']),
      happenedAt = str(j['happened_at']), summary = str(j['summary']), state = str(j['state']),
      disputeNote = str(j['dispute_note']), isMe = boolean(j['is_me']), addedByMe = boolean(j['added_by_me']),
      evidence = [for (final e in objList(j['evidence']))
        str(e['label']).isNotEmpty ? str(e['label']) : boolean(e['private']) ? 'a private item' : 'a reference'];

  final String id, categoryLabel, name, happenedAt, summary, state, disputeNote;
  final bool isMe, addedByMe;
  final List<String> evidence;

  String get stateWords => switch (state) {
    'confirmed' => 'Confirmed', 'disputed' => 'Disputed', _ => 'Waiting for them to confirm' };
}

class AiUse {
  AiUse.fromJson(Json j) : id = str(j['id']), tool = str(j['agent_or_model']), tasks = strList(j['tasks']);

  final String id, tool;
  final List<String> tasks;
}

class HumanRecord {
  HumanRecord.fromJson(Json j)
    : id = str(j['id']), title = str(j['title']),
      itemTitle = j['item'] == null ? null : str(obj(j['item'])['title']), groupId = strOrNull(j['group_id']),
      groupName = strOrNull(j['group_name']), createdBy = str(j['created_by_name']), sealed = j['status'] == 'sealed',
      sealedAt = strOrNull(j['sealed_at']), version = integer(j['version']), previousId = strOrNull(j['previous_id']),
      newerId = strOrNull(j['newer_id']), canEdit = boolean(j['can_edit']), isCreator = boolean(j['is_creator']),
      blockers = strList(j['blockers']), canImportAi = boolean(j['can_import_ai']),
      contributions = [for (final c in objList(j['human_contributions'])) Contribution.fromJson(c)],
      aiUses = [for (final a in objList(j['ai_involvement'])) AiUse.fromJson(a)];

  final String id, title, createdBy;
  final String? itemTitle, groupId, groupName, sealedAt, previousId, newerId;
  final int version;
  final bool sealed, canEdit, isCreator, canImportAi;
  final List<String> blockers;
  final List<Contribution> contributions;
  final List<AiUse> aiUses;

  bool get waitingForMe => !sealed && contributions.any((c) => c.isMe && c.state == 'waiting');
}

typedef Named = ({String id, String name});

List<Named> _named(Object? v, String key) =>
  [for (final j in objList(v)) (id: str(j['id']), name: str(j[key]))];

class Pickables {
  Pickables.fromJson(Json j)
    : groups = [for (final g in objList(j['groups']))
        (id: str(g['id']), name: str(g['name']), members: _named(g['members'], 'name'))],
      connections = _named(j['connections'], 'name'), titles = _named(j['titles'], 'title'),
      seals = [for (final s in objList(j['seals'])) (id: str(s['id']), name: 'Seal: ${str(s['kind'])}, '
        '${str(s['sealed_at']).split('T').first}')];

  final List<({String id, String name, List<Named> members})> groups;
  final List<Named> connections, titles, seals;
}

class HumanHandClient {
  HumanHandClient(this.http);

  final JsonHttp http;

  Future<List<HumanRecord>> list() async => [
    for (final r in objList(obj(await http.get('$_v/records'))['records'])) HumanRecord.fromJson(r)];

  Future<HumanRecord> get(String id) async => HumanRecord.fromJson(obj(await http.get(_rec(id))));

  Future<Map<String, String>> categories() async => {
    for (final e in obj(obj(await http.get('$_v/categories'))['categories']).entries) e.key: str(e.value)};

  Future<Pickables> pickables() async => Pickables.fromJson(obj(await http.get('$_v/pickables')));

  Future<HumanRecord> create({required String title, String? groupId, String? itemId}) async => HumanRecord.fromJson(
    obj(await http.post('$_v/records', body: {'title': title, 'group_id': ?groupId, 'item_id': ?itemId})));

  Future<void> remove(String id) => http.delete(_rec(id));

  Future<void> addContribution(String id, {required String category, String? userId, required String happenedAt,
      required String summary, required List<Json> evidence}) => http.post('${_rec(id)}/entries', body: {
    'category': category, 'user_id': ?userId, 'happened_at': happenedAt, 'summary': summary, 'evidence': evidence});

  Future<void> removeContribution(String id, String entryId) => http.delete('${_rec(id)}/entries/${_e(entryId)}');
  Future<void> confirm(String entryId) => http.post('$_v/entries/${_e(entryId)}/confirm');
  Future<void> dispute(String entryId, String reason) =>
    http.post('$_v/entries/${_e(entryId)}/dispute', body: {'reason': reason});
  Future<void> addAiUse(String id, String tool, List<String> tasks) =>
    http.post('${_rec(id)}/ai-uses', body: {'agent_or_model': tool, 'tasks': tasks});
  Future<void> removeAiUse(String id, String useId) => http.delete('${_rec(id)}/ai-uses/${_e(useId)}');
  Future<int> importAiUses(String id) async =>
    objList(obj(await http.post('${_rec(id)}/ai-uses/import'))['imported']).length;
  Future<void> seal(String id) => http.post('${_rec(id)}/seal');
  Future<String> amend(String id) async => str(obj(await http.post('${_rec(id)}/amend'))['id']);

  /// The server's own bytes, so that the shared file is exactly what can be verified.
  Future<Uint8List> exportRecord(String id) => http.bytes('${_rec(id)}/export/record');
  Future<Uint8List> inventorship(String id) => http.bytes('${_rec(id)}/export/inventorship');
  Future<({String filename, String html})> page(String id) async {
    final j = obj(await http.get('${_rec(id)}/export/page'));
    return (filename: str(j['filename'], 'record.html'), html: str(j['html']));
  }
  Future<({String text, String note})> journal(String id) async {
    final j = obj(await http.get('${_rec(id)}/export/journal'));
    return (text: str(j['statement_text']), note: str(j['note']));
  }
}
