/// Typed client for `services/agora/modules/assists/router.py`: the thank-you lists and their actions.
library;

import '../api/json_http.dart';

const assistsPage = 20;
const assistMinText = 40;
const assistMaxText = 1500;

const _kinds = {
  'paper': 'A paper', 'project': 'A project', 'other': 'Other help', 'general': 'Other help',
  'missingpiece': 'Missing Piece', 'secondopinion': 'Second Opinion', 'favorloops': 'Favor Loops',
  'coldread': 'Cold Read', 'overmyshoulder': 'Over My Shoulder', 'outside_ear': 'Outside Ear',
  'grantshelf': 'Grant Shelf', 'proam_request': 'Pro-Am request',
};

String assistKindLabel(String? kind) => _kinds[kind ?? 'general'] ?? 'Other help';

/// One thank-you as its writer or receiver sees it.
class Assist {
  const Assist({required this.id, this.giverName = 'A member', this.receiverName = 'A member', this.text = '',
    this.kind, this.link, this.status = 'pending', this.visible = false, this.edited = false, this.sha256 = '',
    this.editsLeft = 0, this.createdAt});

  factory Assist.fromJson(Json j) => Assist(id: str(j['id']), giverName: str(j['giver_name'], 'A member'),
    receiverName: str(j['receiver_name'], 'A member'), text: str(j['text']), kind: strOrNull(j['context_kind']),
    link: strOrNull(j['link']), status: str(j['status'], 'pending'), visible: boolean(j['visible']),
    edited: boolean(j['edited']), sha256: str(j['sha256']), editsLeft: integer(j['edits_left']),
    createdAt: date(j['created_at']));

  final String id;
  final String giverName;
  final String receiverName;
  final String text;
  final String? kind;
  final String? link;

  /// `pending`, `accepted`, `declined` or `withdrawn`.
  final String status;
  final bool visible;
  final bool edited;
  final String sha256;
  final int editsLeft;
  final DateTime? createdAt;
}

class AssistsClient {
  AssistsClient(this.http);

  final JsonHttp http;
  static const _v = '/v1/assists';

  String _one(String id) => '$_v/${Uri.encodeComponent(id)}';

  Future<List<Assist>> _list(String box, int limit) async => [
    for (final r in objList(await http.get('$_v/$box', query: {'limit': limit}))) Assist.fromJson(r)];

  Future<List<Assist>> received({int limit = assistsPage}) => _list('received', limit);

  Future<List<Assist>> given({int limit = assistsPage}) => _list('given', limit);

  Future<void> give({required String receiverId, required String text, String kind = 'other', String link = ''}) =>
    http.post(_v, body: {'receiver_id': receiverId, 'text': text, 'context_kind': kind,
      if (link.isNotEmpty) 'link': link});

  Future<void> edit(String id, {required String text, required String kind, String link = ''}) =>
    http.patch(_one(id), body: {'text': text, 'context_kind': kind, 'link': link.isEmpty ? null : link});

  Future<void> withdraw(String id) => http.post('${_one(id)}/withdraw');

  /// [sha256] is the fingerprint of the text the member read: the server refuses if it changed since.
  Future<void> accept(String id, {required bool visible, required String sha256}) =>
    http.post('${_one(id)}/respond', body: {'accept': true, 'visible': visible, 'sha256': sha256});

  Future<void> decline(String id) => http.post('${_one(id)}/respond', body: {'accept': false});

  Future<void> setVisible(String id, bool visible) =>
    http.post('${_one(id)}/visibility', body: {'visible': visible});

  /// {ok, sealed_at, ...} from the seal check.
  Future<Json> verify(String id) async => obj(await http.get('${_one(id)}/verify'));

  /// What [userId] chose to show: (how many in all, the newest [limit]).
  Future<(int, List<Json>)> shownBy(String userId, {int limit = assistsPage}) async {
    final j = obj(await http.get('$_v/user/${Uri.encodeComponent(userId)}', query: {'limit': limit}));
    return (integer(j['count']), objList(j['recent']));
  }
}
