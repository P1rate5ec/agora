/// Questions: Agora's open-questions forum (`/v1/questions`), typed from
/// `services/agora/modules/questions/README.md` and `views.py` as read on 2026-12-10.
library;

import 'json_http.dart';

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

/// `author` card: anonymous authors arrive as `{user_id: null, display_name: "Anonymous member"}`.
class QuestionAuthor {
  const QuestionAuthor({this.userId, required this.displayName, this.anonymous = false,
    this.mine = false, this.careerStage, this.fields = const []});

  factory QuestionAuthor.fromJson(Json j) => QuestionAuthor(
    userId: strOrNull(j['user_id']), displayName: str(j['display_name']),
    anonymous: boolean(j['anonymous']), mine: boolean(j['mine']),
    careerStage: strOrNull(j['career_stage']), fields: strList(j['fields']));

  final String? userId;
  final String displayName;
  final bool anonymous;
  final bool mine;
  final String? careerStage;
  final List<String> fields;

  /// The name to show. The server already hides anonymous writers; this never invents one.
  String get label {
    if (anonymous && !mine) return 'Anonymous member';
    final n = displayName.trim();
    if (n.isEmpty) return anonymous ? 'Anonymous member' : 'Member';
    return mine && anonymous ? '$n (anonymous)' : n;
  }
}

/// A field's community, shown as `a/<slug>`.
class QuestionCommunity {
  const QuestionCommunity({required this.slug, required this.name, this.questions = 0,
    this.joined = false, this.fromProfile = false});

  factory QuestionCommunity.fromJson(Json j) => QuestionCommunity(
    slug: str(j['slug']), name: str(j['name'], str(j['slug'])),
    questions: integer(j['questions']), joined: boolean(j['joined']),
    fromProfile: boolean(j['from_profile']));

  final String slug;
  final String name;
  final int questions;
  final bool joined;
  final bool fromProfile;

  String get label => 'a/$slug';
}

/// `GET /communities`: the member's home communities, popular ones and tags.
class QuestionCommunities {
  const QuestionCommunities({this.home = const [], this.popular = const [], this.tags = const []});

  factory QuestionCommunities.fromJson(Json j) => QuestionCommunities(
    home: [for (final c in objList(j['home'])) QuestionCommunity.fromJson(c)],
    popular: [for (final c in objList(j['popular'])) QuestionCommunity.fromJson(c)],
    tags: strList(j['tags']));

  final List<QuestionCommunity> home;
  final List<QuestionCommunity> popular;
  final List<String> tags;

  List<QuestionCommunity> get all => [...home, ...popular];
}

/// What the viewer may do on a question (`can`, full shape only).
class QuestionCan {
  const QuestionCan({this.answer = false, this.reply = false, this.edit = false, this.close = false,
    this.delete = false, this.vote = false, this.accept = false, this.follow = false});

  factory QuestionCan.fromJson(Json j) => QuestionCan(
    answer: boolean(j['answer']), reply: boolean(j['reply']), edit: boolean(j['edit']),
    close: boolean(j['close']), delete: boolean(j['delete']), vote: boolean(j['vote']),
    accept: boolean(j['accept']), follow: boolean(j['follow']));

  final bool answer, reply, edit, close, delete, vote, accept, follow;
}

/// One question in a list (brief); [QuestionFull] adds the body and the thread.
class QuestionBrief {
  const QuestionBrief({required this.id, required this.title, this.excerpt = '',
    this.communities = const [], this.tags = const [], this.audience = 'members',
    this.groupName, this.anonymous = false, required this.author, this.status = 'open',
    this.answerCount = 0, this.score = 0, this.answered = false, this.createdAt,
    this.lastActivityAt, this.editedAt, this.myVote = 0, this.following = false,
    this.mine = false, this.removedReason});

  factory QuestionBrief.fromJson(Json j) => QuestionBrief(
    id: str(j['id']), title: str(j['title']), excerpt: str(j['excerpt']),
    communities: _communities(j),
    tags: strList(j['tags']), audience: str(j['audience'], 'members'),
    groupName: j['group'] is Map ? strOrNull(obj(j['group'])['name']) : null,
    anonymous: boolean(j['anonymous']),
    author: QuestionAuthor.fromJson(obj(j['author'])),
    status: str(j['status'], 'open'), answerCount: integer(j['answer_count']),
    score: integer(j['score']), answered: boolean(j['answered']),
    createdAt: date(j['created_at']), lastActivityAt: date(j['last_activity_at']),
    editedAt: date(j['edited_at']), myVote: integer(j['my_vote']),
    following: boolean(j['following']), mine: boolean(j['mine']),
    removedReason: strOrNull(j['removed_reason']));

  final String id;
  final String title;
  final String excerpt;
  final List<QuestionCommunity> communities;
  final List<String> tags;
  final String audience;
  final String? groupName;
  final bool anonymous;
  final QuestionAuthor author;
  final String status;
  final int answerCount;
  final int score;
  final bool answered;
  final DateTime? createdAt;
  final DateTime? lastActivityAt;
  final DateTime? editedAt;
  final int myVote;
  final bool following;
  final bool mine;
  final String? removedReason;
}

List<QuestionCommunity> _communities(Json j) {
  final c = objList(j['communities']);
  if (c.isNotEmpty) return [for (final x in c) QuestionCommunity.fromJson(x)];
  // Older shape: plain field names.
  return [for (final f in strList(j['fields']))
    QuestionCommunity(slug: f.toLowerCase().replaceAll(RegExp(r'[^a-z0-9]+'), '-'), name: f)];
}

/// What the viewer may do on one post.
class PostCan {
  const PostCan({this.reply = false, this.edit = false, this.delete = false, this.vote = false,
    this.accept = false});

  factory PostCan.fromJson(Json j) => PostCan(reply: boolean(j['reply']), edit: boolean(j['edit']),
    delete: boolean(j['delete']), vote: boolean(j['vote']), accept: boolean(j['accept']));

  final bool reply, edit, delete, vote, accept;
}

/// An answer (top-level) or a reply, with its own replies (depth up to 8).
class QuestionPost {
  const QuestionPost({required this.id, this.kind = 'answer', this.parentId, this.depth = 0,
    this.body = '', this.status = 'visible', this.author, this.score = 0, this.myVote = 0,
    this.accepted = false, this.createdAt, this.editedAt, this.mine = false, this.removedReason,
    this.can = const PostCan(), this.replies = const []});

  factory QuestionPost.fromJson(Json j) => QuestionPost(
    id: str(j['id']), kind: str(j['kind'], 'answer'), parentId: strOrNull(j['parent_id']),
    depth: integer(j['depth']), body: str(j['body']), status: str(j['status'], 'visible'),
    author: j['author'] is Map ? QuestionAuthor.fromJson(obj(j['author'])) : null,
    score: integer(j['score']), myVote: integer(j['my_vote']), accepted: boolean(j['accepted']),
    createdAt: date(j['created_at']), editedAt: date(j['edited_at']), mine: boolean(j['mine']),
    removedReason: strOrNull(j['removed_reason']), can: PostCan.fromJson(obj(j['can'])),
    replies: [for (final r in objList(j['replies'])) QuestionPost.fromJson(r)]);

  final String id;
  final String kind;
  final String? parentId;
  final int depth;
  final String body;
  final String status;
  final QuestionAuthor? author;
  final int score;
  final int myVote;
  final bool accepted;
  final DateTime? createdAt;
  final DateTime? editedAt;
  final bool mine;
  final String? removedReason;
  final PostCan can;
  final List<QuestionPost> replies;

  bool get gone => status != 'visible';

  /// This post and every reply under it.
  int get threadSize => 1 + replies.fold(0, (n, r) => n + r.threadSize);
}

/// The question page (`GET /{id}`).
class QuestionFull {
  const QuestionFull({required this.brief, this.body = '', this.acceptedPostId,
    this.commentSort = 'best', this.answers = const [], this.replies = const [],
    this.can = const QuestionCan(), this.postId});

  factory QuestionFull.fromJson(Json j) => QuestionFull(
    brief: QuestionBrief.fromJson(j), body: str(j['body']),
    acceptedPostId: strOrNull(j['accepted_post_id']), commentSort: str(j['comment_sort'], 'best'),
    answers: [for (final p in objList(j['answers'])) QuestionPost.fromJson(p)],
    replies: [for (final p in objList(j['replies'])) QuestionPost.fromJson(p)],
    can: QuestionCan.fromJson(obj(j['can'])), postId: strOrNull(j['post_id']));

  final QuestionBrief brief;
  final String body;
  final String? acceptedPostId;
  final String commentSort;
  final List<QuestionPost> answers;

  /// Replies on the question itself (not answers).
  final List<QuestionPost> replies;
  final QuestionCan can;

  /// Set on `POST /{id}/posts`: the new post's id.
  final String? postId;

  String get id => brief.id;
}

/// One page of a list.
class QuestionPage {
  const QuestionPage({this.items = const [], this.nextCursor, this.needsFields = false});

  factory QuestionPage.fromJson(Json j) => QuestionPage(
    items: [for (final q in objList(j['items'])) QuestionBrief.fromJson(q)],
    nextCursor: j['next_cursor'] == null ? null : integer(j['next_cursor']),
    needsFields: boolean(j['needs_fields']));

  final List<QuestionBrief> items;
  final int? nextCursor;

  /// `home` had nothing to show because the member has no fields or joined communities.
  final bool needsFields;
}

/// `GET /similar?title=` items.
class SimilarQuestion {
  const SimilarQuestion({required this.id, required this.title, this.answerCount = 0,
    this.answered = false});

  factory SimilarQuestion.fromJson(Json j) => SimilarQuestion(id: str(j['id']),
    title: str(j['title']), answerCount: integer(j['answer_count']), answered: boolean(j['answered']));

  final String id;
  final String title;
  final int answerCount;
  final bool answered;
}

/// `PUT .../vote` -> `{target_id, score, my_vote}`.
class VoteResult {
  const VoteResult({required this.targetId, required this.score, required this.myVote});

  factory VoteResult.fromJson(Json j) => VoteResult(targetId: str(j['target_id']),
    score: integer(j['score']), myVote: integer(j['my_vote']));

  final String targetId;
  final int score;
  final int myVote;
}

/// Client for `/v1/questions` (reached as `AgoraClient.questions`).
class QuestionsClient {
  QuestionsClient(this.http);

  final JsonHttp http;

  static const _p = '/v1/questions';

  Future<QuestionPage> list({String scope = 'all', String sort = 'hot', String t = 'all',
      String? field, String? tag, String? q, String? groupId, int cursor = 0, int limit = 20}) async =>
    QuestionPage.fromJson(obj(await http.get(_p, query: {
      'scope': scope, 'sort': sort,
      if (sort == 'top' || sort == 'controversial') 't': t,
      if (field != null && field.isNotEmpty) 'field': field,
      if (tag != null && tag.isNotEmpty) 'tag': tag,
      if (q != null && q.trim().isNotEmpty) 'q': q.trim(),
      'group_id': ?groupId,
      if (cursor > 0) 'cursor': cursor,
      'limit': limit,
    })));

  Future<QuestionCommunities> communities() async =>
    QuestionCommunities.fromJson(obj(await http.get('$_p/communities')));

  Future<bool> joinCommunity(String slug, {required bool on}) async =>
    boolean(obj(await http.put('$_p/communities/${Uri.encodeComponent(slug)}/join', body: {'on': on}))['joined']);

  Future<List<SimilarQuestion>> similar(String title) async =>
    [for (final i in objList(obj(await http.get('$_p/similar', query: {'title': title}))['items']))
      SimilarQuestion.fromJson(i)];

  Future<QuestionFull> ask({required String title, String body = '', List<String> fields = const [],
      List<String> tags = const [], String audience = 'members', String? groupId,
      bool anonymous = false}) async =>
    QuestionFull.fromJson(obj(await http.post(_p, body: {
      'title': title, 'body': body, 'fields': fields, 'tags': tags, 'audience': audience,
      'group_id': ?groupId, 'anonymous': anonymous,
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

  /// Answer (top level) or reply (with [parentId]). Returns the whole page; `postId` is the new post.
  Future<QuestionFull> write(String questionId, String body, {String? parentId,
      bool anonymous = false}) async =>
    QuestionFull.fromJson(obj(await http.post('$_p/${_id(questionId)}/posts', body: {
      'body': body, 'parent_id': ?parentId,
      'kind': parentId == null ? 'answer' : 'reply', 'anonymous': anonymous,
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

  Future<void> report(String questionId, {required String reason, String details = ''}) =>
    http.post('$_p/${_id(questionId)}/report', body: {'reason': reason, 'details': details});

  Future<void> reportPost(String postId, {required String reason, String details = ''}) =>
    http.post('$_p/posts/${_id(postId)}/report', body: {'reason': reason, 'details': details});

  static String _id(String id) => Uri.encodeComponent(id);
}
