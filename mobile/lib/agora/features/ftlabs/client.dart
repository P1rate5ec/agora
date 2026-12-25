/// Fine-tuning labs over `/v1/ftlabs` (services/agora/modules/ftlabs/router.py and views.py), for the group's side.
/// The lab team's work (plans, data files, training) stays on the website.
library;

import '../../api/json_http.dart';

const _v = '/v1/ftlabs';
String _e(String id) => Uri.encodeComponent(id);
String _at(String id) => '$_v/engagements/${_e(id)}';

class Lab {
  Lab.fromJson(Json j)
    : id = str(j['id']), name = str(j['name']), field = str(j['field']), description = str(j['description']),
      capacity = integer(j['capacity']), freePlaces = integer(j['free_places']),
      staff = [for (final s in objList(j['staff'])) '${str(s['name'])} (${str(s['title']).toLowerCase()})'];

  final String id, name, field, description;
  final int capacity, freePlaces;
  final List<String> staff;
}

class LabOptions {
  LabOptions.fromJson(Json j)
    : practice = boolean(j['practice']), locations = strList(j['locations']),
      baseModels = [for (final m in objList(j['base_models'])) (key: str(m['key']), label: str(m['label']))];

  final bool practice;
  final List<String> locations;
  final List<({String key, String label})> baseModels;
}

class EngagementRow {
  EngagementRow.fromJson(Json j)
    : id = str(j['id']), labName = str(j['lab_name']), groupName = str(j['group_name']), goal = str(j['goal']),
      status = str(j['status']), asGroup = boolean(j['as_group']), updatedAt = str(j['updated_at']);

  final String id, labName, groupName, goal, status, updatedAt;
  final bool asGroup;
}

class MySource {
  MySource.fromJson(Json j)
    : id = str(j['id']), name = str(j['name']), status = str(j['status']), groupName = str(j['group_name']),
      engagementStatus = str(j['engagement_status']);

  final String id, name, status, groupName, engagementStatus;
}

typedef YouCan = ({bool isStaff, bool isGroupAdmin, bool isMember, bool agree, bool decide, bool end});

class Terms {
  Terms.fromJson(Json j)
    : version = integer(j['version']), baseModel = str(j['base_model']), location = str(j['training_location']),
      note = str(j['plan_note']), sha256 = str(j['sha256']), agreed = boolean(j['agreed']),
      questions = integer(j['questions']), proposedBy = str(j['proposed_by']), priceMinor = integer(j['price_minor']),
      currency = str(j['currency']), examMode = obj(j['acceptance'])['mode'] == 'exam',
      threshold = number(obj(j['acceptance'])['threshold']);

  final int version, questions, priceMinor;
  final String baseModel, location, note, sha256, proposedBy, currency;
  final bool agreed, examMode;
  final double threshold;
}

class TrainingRun {
  TrainingRun.fromJson(Json j, {required String agreedModel})
    : id = str(j['id']), status = str(j['status']), progress = number(j['progress']),
      practice = boolean(j['practice']), stopping = boolean(j['stopping']), failure = str(j['failure']),
      weightsSha256 = str(obj(j['result'])['weights_sha256']),
      metrics = obj(obj(j['result'])['metrics']),
      onAgreedModel = agreedModel.isEmpty || obj(j['spec'])['base_model'] == null
        || obj(j['spec'])['base_model'] == agreedModel;

  final String id, status, failure, weightsSha256;
  final double progress;
  final bool practice, stopping, onAgreedModel;
  final Json metrics;
}

class Engagement {
  Engagement.fromJson(Json j)
    : id = str(j['id']), labName = str(j['lab_name']), groupName = str(j['group_name']), goal = str(j['goal']),
      status = str(j['status']), requestedBy = str(j['requested_by']), team = strList(j['team']),
      modelLabel = strOrNull(obj(j['base_model_info'])['label']),
      modelLicence = strOrNull(obj(j['base_model_info'])['licence']),
      terms = j['terms'] == null ? null : Terms.fromJson(obj(j['terms'])), agreedBy = str(j['agreed_by']),
      examMode = obj(j['acceptance'])['mode'] == 'exam', threshold = number(obj(j['acceptance'])['threshold']),
      dealId = strOrNull(j['deal_id']), endReason = str(j['end_reason']),
      milestones = [for (final m in objList(j['milestones']))
        (title: str(m['title']), due: strOrNull(m['due']), done: boolean(m['done']))],
      hasData = objList(j['sources']).any((s) => s['status'] == 'active'),
      runs = [for (final r in objList(j['jobs'])) TrainingRun.fromJson(r, agreedModel: str(j['base_model']))],
      evals = [for (final v in objList(j['evals']))
        (jobId: str(v['job_id']), score: number(v['score']), passed: boolean(v['passed']))],
      readyToAccept = strList(j['ready_to_accept']),
      acceptedBy = strOrNull(obj(j['accepted'])['by']), acceptedAt = strOrNull(obj(j['accepted'])['at']),
      acceptedNote = str(obj(j['accepted'])['note']),
      handedOverAt = objList(j['handover']).isEmpty ? null : str(objList(j['handover']).last['at']),
      history = [for (final h in objList(j['history']))
        (kind: str(h['kind']), by: str(h['by']), note: str(h['note']), at: str(h['at']))],
      can = _can(obj(j['you_can']));

  static YouCan _can(Json c) => (isStaff: boolean(c['is_staff']), isGroupAdmin: boolean(c['is_group_admin']),
    isMember: boolean(c['is_member']), agree: boolean(c['agree']), decide: boolean(c['decide']),
    end: boolean(c['end']));

  final String id, labName, groupName, goal, status, requestedBy, agreedBy, endReason, acceptedNote;
  final List<String> team, readyToAccept;
  final String? modelLabel, modelLicence, dealId, acceptedBy, acceptedAt, handedOverAt;
  final Terms? terms;
  final bool examMode, hasData;
  final double threshold;
  final List<({String title, String? due, bool done})> milestones;
  final List<TrainingRun> runs;
  final List<({String jobId, double score, bool passed})> evals;
  final List<({String kind, String by, String note, String at})> history;
  final YouCan can;

  /// Finished runs on the agreed starting model: what can be accepted.
  List<TrainingRun> get finished => [for (final r in runs) if (r.status == 'succeeded' && r.onAgreedModel) r];
}

class FtLabsClient {
  FtLabsClient(this.http);

  final JsonHttp http;

  Future<LabOptions> options() async => LabOptions.fromJson(obj(await http.get('$_v/options')));
  Future<List<Lab>> labs() async => [for (final l in objList(await http.get('$_v/labs'))) Lab.fromJson(l)];
  Future<List<EngagementRow>> mine() async =>
    [for (final r in objList(await http.get('$_v/engagements'))) EngagementRow.fromJson(r)];
  Future<List<MySource>> mySources() async =>
    [for (final s in objList(await http.get('$_v/my-sources'))) MySource.fromJson(s)];
  Future<void> withdraw(String sourceId) => http.post('$_v/sources/${_e(sourceId)}/withdraw');
  Future<Engagement> get(String id) async => Engagement.fromJson(obj(await http.get(_at(id))));

  Future<String> request(String labId, {required String groupId, required String goal, required String baseModel,
      required String location}) async => str(obj(await http.post('$_v/labs/${_e(labId)}/engagements',
    body: {'group_id': groupId, 'goal': goal, 'base_model': baseModel, 'training_location': location}))['id']);

  Future<void> agree(String id, String termsSha256) =>
    http.post('${_at(id)}/agree', body: {'terms_sha256': termsSha256});
  Future<void> end(String id, String note) => http.post('${_at(id)}/end', body: {'note': note});
  Future<void> accept(String id, {required String jobId, required String weightsSha256, required String note}) =>
    http.post('${_at(id)}/accept', body: {'job_id': jobId, 'weights_sha256': weightsSha256, 'note': note});
  Future<void> requestChanges(String id, String note) =>
    http.post('${_at(id)}/request-changes', body: {'note': note});
}
