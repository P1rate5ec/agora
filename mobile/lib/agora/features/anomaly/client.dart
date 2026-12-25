/// The Anomaly Drawer over `/v1/anomaly` (services/agora/modules/anomaly/router.py). A match carries no user id until
/// both sides shared their names.
library;

import '../../api/json_http.dart';

const _v = '/v1/anomaly';
String _e(String id) => Uri.encodeComponent(id);

/// The facts of a result, in the order the form asks for them (web/src/components/anomaly/draft.ts).
const anomalyFacts = ['system', 'method', 'quantity', 'other_names', 'conditions', 'expected', 'observed',
  'magnitude', 'direction'];

class AnomalyEntry {
  AnomalyEntry.fromJson(Json j)
    : id = str(j['id']), mine = boolean(j['mine']), groupId = strOrNull(j['group_id']),
      wordsOnDevice = j['mode'] == 'hash_only', label = str(j['label']), freeText = str(j['free_text']),
      facts = {for (final k in anomalyFacts) k: str(j[k])}, createdAt = str(j['created_at']),
      sealedAt = strOrNull(j['sealed_at']), authorName = strOrNull(j['author_name']),
      seekMatch = j['seek_match'] != false, compareMeaning = boolean(j['compare_meaning']),
      hints = strList(j['hints']), comparing = strOrNull(j['comparing']);

  final String id, label, freeText, createdAt;
  final bool mine, wordsOnDevice, seekMatch, compareMeaning;
  final String? groupId, sealedAt, authorName, comparing;
  final Map<String, String> facts;
  final List<String> hints;

  String get title => label.isNotEmpty ? label
    : facts['system']!.isNotEmpty ? facts['system']! : 'Untitled result';
}

class AnomalyOptions {
  AnomalyOptions.fromJson(Json j)
    : directions = strList(j['directions']), meaning = boolean(j['meaning']),
      waitFrom = _day(j['wait_days'], 0, 3), waitTo = _day(j['wait_days'], 1, 7);

  final List<String> directions;
  final bool meaning;
  final int waitFrom, waitTo;

  static int _day(Object? v, int i, int otherwise) => v is List && v.length > i ? integer(v[i]) : otherwise;
}

class AnomalyMatch {
  AnomalyMatch.fromJson(Json j)
    : id = str(j['match_id']), myEntryId = str(j['my_entry_id']), myEntryLabel = strOrNull(j['my_entry_label']),
      myConsent = j['my_consent'] is bool ? j['my_consent'] as bool : null,
      myNameShared = boolean(j['my_name_shared']), status = str(j['status']), same = strList(j['same']),
      createdOn = str(j['created_on']), endsOn = strOrNull(j['ends_on']),
      penName = str(obj(obj(j['introduction'])['persona'])['pen_name']),
      theirLoggedOn = strOrNull(obj(j['introduction'])['their_logged_on']),
      personId = strOrNull(obj(j['person'])['user_id']), personName = str(obj(j['person'])['display_name']),
      request = str(obj(j['person'])['request'], 'none');

  final String id, myEntryId, status, createdOn, penName, personName, request;
  final String? myEntryLabel, endsOn, theirLoggedOn, personId;
  final bool? myConsent;
  final bool myNameShared;
  final List<String> same;

  /// The match needs an answer from this member.
  bool get needsMe => status == 'pending' && myConsent == null;
}

class AnomalyClient {
  AnomalyClient(this.http);

  final JsonHttp http;

  Future<AnomalyOptions> options() async => AnomalyOptions.fromJson(obj(await http.get('$_v/options')));

  Future<List<AnomalyEntry>> entries() async =>
    [for (final e in objList(await http.get('$_v/entries'))) AnomalyEntry.fromJson(e)];

  Future<AnomalyEntry> entry(String id) async => AnomalyEntry.fromJson(obj(await http.get('$_v/entries/${_e(id)}')));

  Future<AnomalyEntry> create(Json body) async =>
    AnomalyEntry.fromJson(obj(await http.post('$_v/entries', body: body)));

  Future<AnomalyEntry> update(String id, Json body) async =>
    AnomalyEntry.fromJson(obj(await http.patch('$_v/entries/${_e(id)}', body: body)));

  Future<void> remove(String id) => http.delete('$_v/entries/${_e(id)}');

  Future<List<AnomalyMatch>> matches() async =>
    [for (final m in objList(await http.get('$_v/matches'))) AnomalyMatch.fromJson(m)];

  Future<AnomalyMatch> match(String id) async => AnomalyMatch.fromJson(obj(await http.get('$_v/matches/${_e(id)}')));

  /// Step 1: may we show each other our pen names?
  Future<void> consent(String id, bool consent) =>
    http.post('$_v/matches/${_e(id)}/consent', body: {'consent': consent});

  /// Step 2: names are shown, and a connect request is sent, once both have asked for it.
  Future<void> shareName(String id, bool share) =>
    http.post('$_v/matches/${_e(id)}/share-name', body: {'share': share});

  Future<void> end(String id) => http.post('$_v/matches/${_e(id)}/end');

  Future<void> report(String id, String reason, String details) =>
    http.post('$_v/matches/${_e(id)}/report', body: {'reason': reason, 'details': details});
}
