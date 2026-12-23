import 'feed_models.dart';
import 'json_http.dart';

/// The feed, only ever through Agora (`/v1/feed`): the server applies blocks, mutes, muted words, the text check
/// and who may see what, and acts with the member's own linked feed account.
class FeedClient {
  const FeedClient(this.http);

  final JsonHttp http;

  static const _f = '/v1/feed';
  static String _post(String id) => '$_f/posts/${Uri.encodeComponent(id)}';

  Future<FeedTimeline> _page(String path, String? maxId, int limit) async =>
    FeedTimeline.fromJson(await http.get('$_f/$path', query: {'limit': limit, 'max_id': maxId}));

  /// People the member follows, newest first. [maxId] is the previous page's `nextMaxId`.
  Future<FeedTimeline> home({String? maxId, int limit = 40}) => _page('home', maxId, limit);

  Future<FeedTimeline> forYou({String? maxId, int limit = 40}) => _page('for-you', maxId, limit);

  /// Private: only the member sees what they saved.
  Future<FeedTimeline> saved({String? maxId, int limit = 20}) => _page('bookmarks', maxId, limit);

  Future<FeedTimeline> postsOf(String userId, {String? maxId, int limit = 20}) =>
    _page('users/${Uri.encodeComponent(userId)}/posts', maxId, limit);

  Future<FeedThread> thread(String id) async => FeedThread.fromJson(obj(await http.get(_post(id))));

  /// A new post, or a reply to [replyTo]. Returns the post as the member sees it, or null when the server could not
  /// read it back (it exists all the same).
  Future<FeedStatus?> write(String text, {String visibility = 'public', String? replyTo, String? warning,
      List<String> mediaIds = const []}) async {
    final j = obj(await http.post(replyTo == null ? '$_f/posts' : '${_post(replyTo)}/replies', body: {
      'text': text, 'visibility': visibility,
      if (mediaIds.isNotEmpty) 'media_ids': mediaIds,
      if (warning != null) ...{'spoiler_text': warning, 'sensitive': true},
    }));
    return j['status'] is Map ? FeedStatus.fromJson(obj(j['status'])) : null;
  }

  Future<void> delete(String id) => http.delete(_post(id));

  Future<FeedPostState> _set(String id, String what, bool on) async => FeedPostState.fromJson(obj(on
    ? await http.post('${_post(id)}/$what', body: what == 'repost' ? {'visibility': 'public'} : null)
    : await http.delete('${_post(id)}/$what')));

  Future<FeedPostState> like(String id, {required bool on}) => _set(id, 'like', on);
  Future<FeedPostState> repost(String id, {required bool on}) => _set(id, 'repost', on);
  Future<FeedPostState> save(String id, {required bool on}) => _set(id, 'bookmark', on);

  /// Uploads one photo with its description; the server removes location and camera details. Returns its id.
  Future<String> uploadPhoto(List<int> bytes, {required String fileName, required String description}) async {
    final id = str(obj(await http.upload('$_f/media', bytes: bytes, fileName: fileName,
      fields: {'alt': description}))['id']);
    if (id.isEmpty) throw const FormatException('upload without an id');
    return id;
  }

  /// "Discuss in a group": opens (or joins) the group about a post. Returns the group's id.
  Future<String?> discuss(String id) async {
    final j = obj(await http.post('${_post(id)}/discuss'));
    return strOrNull(j['group_id'] ?? j['id']);
  }

  /// "Show less / more like this" on For you: `less`, `more`, or null to take it back. The author is never told.
  Future<void> feedback(String id, String? kind) => kind == null ? http.delete('${_post(id)}/feedback')
    : http.post('${_post(id)}/feedback', body: {'kind': kind});

  Future<FeedSuggestions> suggestions({int limit = 5}) async =>
    FeedSuggestions.fromJson(obj(await http.get('$_f/suggestions', query: {'limit': limit})));

  /// Which of these people the member follows (one read for all of them).
  Future<Map<String, bool>> following(List<String> userIds) async => {
    for (final e in obj(obj(await http.get('$_f/following', query: {'user_ids': userIds.join(',')}))['following']).entries)
      e.key: boolean(e.value)};

  Future<FeedPrefs> preferences() async => FeedPrefs.fromJson(obj(await http.get('$_f/preferences')));

  /// [key] is `home_default`, `personalize`, `learn_from_activity` or `recommendable`.
  Future<FeedPrefs> setPreference(String key, Object value) async =>
    FeedPrefs.fromJson(obj(await http.put('$_f/preferences', body: {key: value})));

  /// Forgets what For you learned from feedback, likes and saves.
  Future<void> forgetSignals() => http.delete('$_f/signals');
}
