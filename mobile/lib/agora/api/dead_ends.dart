/// Dead ends: what did not work, so that others need not repeat it (`services/agora/modules/feed/deadends.py`).
library;

import 'json_http.dart';

class DeadEnd {
  const DeadEnd({required this.id, this.authorId = '', this.title = '', this.body = '', this.methods = const [],
    this.isPublic = false, this.createdAt});

  factory DeadEnd.fromJson(Json j) => DeadEnd(id: str(j['id']), authorId: str(j['author_id']), title: str(j['title']),
    body: str(j['body']), methods: strList(j['methods']), isPublic: j['visibility'] == 'public',
    createdAt: date(j['created_at']));

  final String id, authorId, title, body;
  final List<String> methods;

  /// Every member can read it; otherwise only the author's connections.
  final bool isPublic;
  final DateTime? createdAt;
}

class DeadEndsClient {
  const DeadEndsClient(this.http);

  final JsonHttp http;
  static const _d = '/v1/feed/dead-ends';

  /// The member's own, their connections' and the public ones; the closest to [query] first.
  Future<List<DeadEnd>> search(String query) async => [for (final d in objList(obj(await http.get(_d,
    query: {if (query.isNotEmpty) 'q': query, 'limit': 50}))['items'])) DeadEnd.fromJson(d)];

  Future<DeadEnd> save({String? id, required String title, required String body, required List<String> methods,
      required bool isPublic}) async {
    final data = {'title': title, 'body': body, 'methods': methods, 'visibility': isPublic ? 'public' : 'private'};
    return DeadEnd.fromJson(obj(id == null ? await http.post(_d, body: data)
      : await http.patch('$_d/${Uri.encodeComponent(id)}', body: data)));
  }

  Future<void> delete(String id) => http.delete('$_d/${Uri.encodeComponent(id)}');
}
