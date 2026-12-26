import '../api/json_http.dart';

/// Who Has This Data, matched to `services/agora/modules/datafinder/router.py` as read on 2026-12-25. Listing a dataset
/// and deals are on the website.

const _sizes = {'small': 'Small', 'medium': 'Medium', 'large': 'Large', 'very_large': 'Very large'};
const _access = {'on_request': 'Ask first', 'open': 'Open to anyone', 'collaboration': 'With a collaboration',
  'paid': 'Paid access', 'restricted': 'Restricted'};

/// A short description of data somebody holds; never the data, never the group.
class Dataset {
  const Dataset({required this.ref, required this.name, required this.about, required this.details});

  factory Dataset.fromJson(Json j) => Dataset(ref: str(j['ref']),
    name: [str(j['modality'], 'A dataset'), str(j['organism'])].where((s) => s.isNotEmpty).join(' · '),
    about: [if (_sizes[j['size_bucket']] case final String s) '$s dataset', ?_access[j['access_terms']]].join(' · '),
    details: strList(j['conditions']));

  final String ref, name, about;
  final List<String> details;
}

typedef DataSearch = ({List<Dataset> datasets, bool limited});

/// A request for data, as the one who asked or as the group that was asked sees it.
class DataRequest {
  const DataRequest({required this.id, required this.dataset, required this.message, required this.status,
    required this.createdAt, required this.groupId, required this.groupName, required this.chatGroupId,
    required this.canWithdraw, required this.canDecide, required this.searcherId, required this.searcherName,
    required this.searcherFields});

  factory DataRequest.fromJson(Json j) => DataRequest(id: str(j['id']),
    dataset: j['dataset'] is Map ? Dataset.fromJson(obj(j['dataset'])) : null, message: str(j['message']),
    status: str(j['status']), createdAt: date(j['created_at']), groupId: strOrNull(obj(j['group'])['id']),
    groupName: strOrNull(obj(j['group'])['name']), chatGroupId: strOrNull(j['conversation_group_id']),
    canWithdraw: boolean(j['can_withdraw']), canDecide: boolean(j['can_decide']),
    searcherId: strOrNull(obj(j['searcher'])['user_id']), searcherName: str(obj(j['searcher'])['display_name'], 'A member'),
    searcherFields: strList(j['searcher_fields']));

  final String id, message, status, searcherName;
  final Dataset? dataset;
  final DateTime? createdAt;
  final String? groupId, groupName, chatGroupId, searcherId;
  final bool canWithdraw, canDecide;
  final List<String> searcherFields;
}

class DataFinderApi {
  DataFinderApi(this.http);

  final JsonHttp http;
  static const _v = '/v1/datafinder';
  static const page = 20;

  Future<DataSearch> search(String text, {String modality = '', String organism = ''}) async {
    final j = obj(await http.post('$_v/search', body: {'text': text,
      if (modality.isNotEmpty) 'modality': modality, if (organism.isNotEmpty) 'organism': organism}));
    return (datasets: [for (final d in objList(j['datasets'])) Dataset.fromJson(d)], limited: boolean(j['limited']));
  }

  Future<void> ask(String ref, String message) =>
    http.post('$_v/hits/${Uri.encodeComponent(ref)}/request', body: {'message': message});

  Future<(List<DataRequest>, bool)> _page(String path, int offset) async {
    final rows = objList(await http.get('$_v/$path', query: {'limit': page, 'offset': offset}));
    return ([for (final r in rows) DataRequest.fromJson(r)], rows.length >= page);
  }

  Future<(List<DataRequest>, bool)> mine(int offset) => _page('requests', offset);

  Future<(List<DataRequest>, bool)> inbox(String groupId, int offset) =>
    _page('groups/${Uri.encodeComponent(groupId)}/requests', offset);

  Future<void> withdraw(String id) => http.post('$_v/requests/${Uri.encodeComponent(id)}/withdraw');

  /// [reveal]: both sides see who the other is and a private conversation opens.
  /// The request's state afterwards: `closed` when it could no longer be answered, so nobody was named.
  Future<String> decide(String id, {required bool reveal}) async =>
    str(obj(await http.post('$_v/requests/${Uri.encodeComponent(id)}/decide', body: {'reveal': reveal}))['status']);
}
