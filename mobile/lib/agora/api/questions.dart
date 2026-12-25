/// Questions: Agora's open-questions forum (`/v1/questions`), typed from
/// `services/agora/modules/questions/README.md` and `views.py` as read on 2026-12-10.
library;

import 'json_http.dart';
import 'questions_communities.dart';
import 'questions_models.dart';

export 'questions_communities.dart';
export 'questions_models.dart';

/// List sorts (`sort=`). `top` and `controversial` also take a [questionTimes] window.
const questionSorts = ['hot', 'new', 'top', 'controversial', 'unanswered'];

/// `t=` for `top` / `controversial`.
const questionTimes = ['day', 'week', 'month', 'year', 'all'];

/// List scopes (`scope=`); `group` needs a group id and is not offered on the phone list.
const questionScopes = ['all', 'home', 'following', 'mine'];

/// Comment sorts on a question page (`GET /{id}?sort=`).
const commentSorts = ['best', 'top', 'new', 'old', 'controversial'];

/// Reasons a member can give when reporting a question or a post.
const questionReportReasons = ['spam', 'harassment', 'violence', 'illegal', 'other'];

/// Who can see a question; `group` exists on the server but is not offered when asking from the phone.
const questionAudiences = ['members', 'connections'];

/// Client for `/v1/questions` (reached as `AgoraClient.questions`).
class QuestionsClient {
  QuestionsClient(this.http);

  final JsonHttp http;

  static const _p = '/v1/questions';

  Future<QuestionPage> list({String scope = 'all', String sort = 'hot', String t = 'all',
      String? community, String? field, String? tag, String? q, String? groupId, int cursor = 0,
      int limit = 20}) async =>
    QuestionPage.fromJson(obj(await http.get(_p, query: {
      'scope': scope, 'sort': sort,
      if (sort == 'top' || sort == 'controversial') 't': t,
      if (community != null && community.isNotEmpty) 'c': community,
      if (field != null && field.isNotEmpty) 'field': field,
      if (tag != null && tag.isNotEmpty) 'tag': tag,
      if (q != null && q.trim().isNotEmpty) 'q': q.trim(),
      'group_id': ?groupId,
      if (cursor > 0) 'cursor': cursor,
      'limit': limit,
    })));

  Future<QuestionCommunities> communities() async =>
    QuestionCommunities.fromJson(obj(await http.get('$_p/communities')));

  /// One community with rules (and, for its admins, the admin list).
  Future<QuestionCommunity> community(String slug) async =>
    QuestionCommunity.fromJson(obj(await http.get(_c(slug))));

  /// Asks Agora staff for a new community; it stays `pending` until they review it.
  Future<QuestionCommunity> requestCommunity({required String slug, required String name,
      String description = '', String rules = '', List<String> fields = const []}) async =>
    QuestionCommunity.fromJson(obj(await http.post('$_p/communities', body: {'slug': slug, 'name': name,
      'description': description, 'rules': rules, 'fields': fields})));

  /// Owners and admins: change name, description, rules or fields.
  Future<QuestionCommunity> editCommunity(String slug, {String? name, String? description,
      String? rules, List<String>? fields}) async =>
    QuestionCommunity.fromJson(obj(await http.patch(_c(slug), body: {
      'name': ?name, 'description': ?description, 'rules': ?rules, 'fields': ?fields})));

  Future<CommunityJoin> joinCommunity(String slug, {required bool on}) async =>
    CommunityJoin.fromJson(obj(await http.put('${_c(slug)}/join', body: {'on': on})));

  Future<QuestionCommunity> addCommunityAdmin(String slug, String userId) async =>
    QuestionCommunity.fromJson(obj(await http.post('${_c(slug)}/admins', body: {'user_id': userId})));

  Future<QuestionCommunity> removeCommunityAdmin(String slug, String userId) async =>
    QuestionCommunity.fromJson(obj(await http.delete('${_c(slug)}/admins/${_id(userId)}')));

  /// Admins remove or restore a question or post in their community. [kind] is `question` or `post`.
  /// Returns the new status (`removed` / `visible` / `open` ...). Never sends or reads an author id.
  Future<String> moderate(String slug, {required String kind, required String targetId,
      required bool removed, String reason = ''}) async =>
    str(obj(await http.post('${_c(slug)}/moderate', body: {'kind': kind, 'target_id': targetId,
      'removed': removed, 'reason': reason}))['status']);

  /// Bans the writer of [targetId] from asking, answering and voting here, without learning who
  /// an anonymous writer is. Returns the ban id.
  Future<String> ban(String slug, {required String kind, required String targetId,
      String reason = ''}) async =>
    str(obj(await http.post('${_c(slug)}/bans', body: {'kind': kind, 'target_id': targetId,
      'reason': reason}))['ban_id']);

  Future<List<CommunityBan>> bans(String slug) async =>
    [for (final b in objList(obj(await http.get('${_c(slug)}/bans'))['items'])) CommunityBan.fromJson(b)];

  Future<void> unban(String slug, String banId) => http.delete('${_c(slug)}/bans/${_id(banId)}');

  Future<List<SimilarQuestion>> similar(String title) async =>
    [for (final i in objList(obj(await http.get('$_p/similar', query: {'title': title}))['items']))
      SimilarQuestion.fromJson(i)];

  Future<QuestionFull> ask({required String title, String body = '', List<String> fields = const [],
      List<String> tags = const [], String audience = 'members', String? groupId,
      bool anonymous = false, String? community}) async =>
    QuestionFull.fromJson(obj(await http.post(_p, body: {
      'title': title, 'body': body, 'fields': fields, 'tags': tags, 'audience': audience,
      'group_id': ?groupId, 'anonymous': anonymous, 'community': ?community,
    })));

  Future<QuestionFull> get(String id, {String sort = 'best'}) async =>
    QuestionFull.fromJson(obj(await http.get('$_p/${_id(id)}', query: {'sort': sort})));

  Future<QuestionFull> edit(String id, {String? title, String? body, List<String>? fields,
      List<String>? tags}) async =>
    QuestionFull.fromJson(obj(await http.patch('$_p/${_id(id)}', body: {
      'title': ?title, 'body': ?body, 'fields': ?fields, 'tags': ?tags})));

  Future<void> delete(String id) => http.delete('$_p/${_id(id)}');

  Future<QuestionFull> close(String id, {required bool on}) async =>
    QuestionFull.fromJson(obj(await http.post('$_p/${_id(id)}/close', body: {'on': on})));

  /// Answer (top level) or reply (with [parentId]). Returns the whole page; `postId` is the new post. A null
  /// [anonymous] is left out, and the server keeps them anonymous if they already are on this thread.
  Future<QuestionFull> write(String questionId, String body, {String? parentId,
      bool? anonymous}) async =>
    QuestionFull.fromJson(obj(await http.post('$_p/${_id(questionId)}/posts', body: {
      'body': body, 'parent_id': ?parentId,
      'kind': parentId == null ? 'answer' : 'reply', 'anonymous': ?anonymous,
    })));

  Future<QuestionFull> editPost(String postId, String body) async =>
    QuestionFull.fromJson(obj(await http.patch('$_p/posts/${_id(postId)}', body: {'body': body})));

  Future<void> deletePost(String postId) => http.delete('$_p/posts/${_id(postId)}');

  /// [value] is -1, 0 or 1.
  Future<VoteResult> vote(String questionId, int value) async =>
    VoteResult.fromJson(obj(await http.put('$_p/${_id(questionId)}/vote', body: {'value': value})));

  Future<VoteResult> votePost(String postId, int value) async =>
    VoteResult.fromJson(obj(await http.put('$_p/posts/${_id(postId)}/vote', body: {'value': value})));

  /// Marks [postId] as the accepted answer, or clears it with null.
  Future<QuestionFull> accept(String questionId, String? postId) async =>
    QuestionFull.fromJson(obj(await http.put('$_p/${_id(questionId)}/accept', body: {'post_id': postId})));

  Future<bool> follow(String questionId, {required bool on}) async =>
    boolean(obj(await http.put('$_p/${_id(questionId)}/follow', body: {'on': on}))['following']);

  /// Private bookmark: nobody else learns of it. Returns whether it is saved now.
  Future<bool> save(String questionId, {required bool on}) async =>
    boolean(obj(await http.put('$_p/${_id(questionId)}/save', body: {'on': on}))['saved']);

  Future<void> report(String questionId, {required String reason, String details = ''}) =>
    http.post('$_p/${_id(questionId)}/report', body: {'reason': reason, 'details': details});

  Future<void> reportPost(String postId, {required String reason, String details = ''}) =>
    http.post('$_p/posts/${_id(postId)}/report', body: {'reason': reason, 'details': details});

  static String _id(String id) => Uri.encodeComponent(id);
  static String _c(String slug) => '$_p/communities/${_id(slug)}';
}
