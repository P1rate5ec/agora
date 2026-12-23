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

/// Statuses of a community; only `approved` ones take questions and show in lists.
const communityStatuses = ['pending', 'approved', 'rejected', 'suspended'];

/// `author` card: anonymous authors arrive as `{user_id: null, display_name: "Anonymous member"}`.
class QuestionAuthor {
  const QuestionAuthor({this.userId, required this.displayName, this.anonymous = false,
    this.mine = false, this.careerStage, this.fields = const [], this.flair});

  factory QuestionAuthor.fromJson(Json j) {
    final anonymous = boolean(j['anonymous']);
    final f = j['flair'] is Map ? strOrNull(obj(j['flair'])['label'])?.trim() : null;
    return QuestionAuthor(
      userId: strOrNull(j['user_id']), displayName: str(j['display_name']),
      anonymous: anonymous, mine: boolean(j['mine']),
      careerStage: strOrNull(j['career_stage']), fields: strList(j['fields']),
      // Never on anonymous writers, even if a server sent one.
      flair: anonymous || f == null || f.isEmpty ? null : f);
  }

  final String? userId;
  final String displayName;
  final bool anonymous;
  final bool mine;
  final String? careerStage;
  final List<String> fields;

  /// `flair.label` from Radiants (Agora's karma), e.g. a rank; null when none.
  final String? flair;

  /// The name to show. The server already hides anonymous writers; this never invents one.
  String get label {
    if (anonymous && !mine) return 'Anonymous member';
    final n = displayName.trim();
    if (n.isEmpty) return anonymous ? 'Anonymous member' : 'Member';
    return mine && anonymous ? '$n (anonymous)' : n;
  }
}

/// An admin of a community (`admins`, shown to admins only).
class CommunityAdmin {
  const CommunityAdmin({required this.userId, this.role = 'admin', this.displayName = ''});

  factory CommunityAdmin.fromJson(Json j) => CommunityAdmin(userId: str(j['user_id']),
    role: str(j['role'], 'admin'), displayName: str(j['display_name']));

  final String userId;
  final String role;
  final String displayName;
}

/// Text an admin changed that Agora staff have not accepted yet; only the changed parts are set.
class CommunityEdit {
  const CommunityEdit({this.name, this.description, this.rules, this.at});

  static CommunityEdit? fromJson(Object? v) {
    if (v is! Map) return null;
    final j = obj(v);
    String? text(String k) => j[k] is String ? j[k] as String : null; // an emptied text is a change too
    return CommunityEdit(name: text('name'), description: text('description'), rules: text('rules'),
      at: date(j['at']));
  }

  final String? name;
  final String? description;
  final String? rules;
  final DateTime? at;
}

/// A community (`a/<slug>`, Agora's subreddit). Briefs carry only slug and name; `GET /communities`
/// adds the card fields; `GET /communities/{slug}` adds rules, created_at, banned and (admins) admins.
class QuestionCommunity {
  const QuestionCommunity({required this.slug, required this.name, this.description = '',
    this.fields = const [], this.status = 'approved', this.members = 0, this.questions = 0,
    this.joined = false, this.role, this.fromProfile = false, this.reviewNote, this.rules = '',
    this.createdAt, this.banned = false, this.admins = const [], this.pendingEdit});

  factory QuestionCommunity.fromJson(Json j) => QuestionCommunity(
    slug: str(j['slug']), name: str(j['name'], str(j['slug'])),
    description: str(j['description']), fields: strList(j['fields']),
    status: str(j['status'], 'approved'), members: integer(j['members']),
    questions: integer(j['questions']), joined: boolean(j['joined']),
    role: switch (strOrNull(j['role'])) { 'owner' => 'owner', 'admin' => 'admin', _ => null },
    fromProfile: boolean(j['from_profile']), reviewNote: strOrNull(j['review_note']),
    rules: str(j['rules']), createdAt: date(j['created_at']), banned: boolean(j['banned']),
    admins: [for (final a in objList(j['admins'])) CommunityAdmin.fromJson(a)],
    pendingEdit: CommunityEdit.fromJson(j['pending_edit']));

  final String slug;
  final String name;
  final String description;
  final List<String> fields;

  /// pending | approved | rejected | suspended.
  final String status;
  final int members;
  final int questions;
  final bool joined;

  /// `owner`, `admin` or null (the viewer's role here).
  final String? role;
  final bool fromProfile;

  /// Staff's note on the member's own request while it is not approved.
  final String? reviewNote;
  final String rules;
  final DateTime? createdAt;

  /// The viewer may read but not ask, answer or vote here.
  final bool banned;
  final List<CommunityAdmin> admins;

  /// Admins only: a change waiting for Agora staff.
  final CommunityEdit? pendingEdit;

  String get label => 'a/$slug';
  bool get approved => status == 'approved';
  bool get isAdmin => role != null;

  QuestionCommunity copyWith({bool? joined, int? members}) => QuestionCommunity(slug: slug, name: name,
    description: description, fields: fields, status: status, members: members ?? this.members,
    questions: questions, joined: joined ?? this.joined, role: role, fromProfile: fromProfile,
    reviewNote: reviewNote, rules: rules, createdAt: createdAt, banned: banned, admins: admins,
    pendingEdit: pendingEdit);
}

/// A research field offered when asking (`fields` of `GET /communities`).
class QuestionField {
  const QuestionField({required this.slug, required this.name, this.fromProfile = false});

  factory QuestionField.fromJson(Json j) => QuestionField(slug: str(j['slug']),
    name: str(j['name'], str(j['slug'])), fromProfile: boolean(j['from_profile']));

  final String slug;
  final String name;
  final bool fromProfile;
}

/// `GET /communities`: the member's own (joined, admin of, requests in review), popular ones,
/// their profile fields and tags.
class QuestionCommunities {
  const QuestionCommunities({this.home = const [], this.popular = const [], this.fields = const [],
    this.tags = const []});

  factory QuestionCommunities.fromJson(Json j) => QuestionCommunities(
    home: [for (final c in objList(j['home'])) QuestionCommunity.fromJson(c)],
    popular: [for (final c in objList(j['popular'])) QuestionCommunity.fromJson(c)],
    fields: [for (final f in objList(j['fields'])) QuestionField.fromJson(f)],
    tags: strList(j['tags']));

  final List<QuestionCommunity> home;
  final List<QuestionCommunity> popular;
  final List<QuestionField> fields;
  final List<String> tags;

  List<QuestionCommunity> get all => [...home, ...popular];

  /// The filter rail: approved communities, the member's own first, then popular ones.
  List<QuestionCommunity> get rail => [for (final c in all) if (c.approved) c];

  /// Where the member can ask: approved communities they joined or run.
  List<QuestionCommunity> get askable => [for (final c in all) if (c.approved && (c.joined || c.isAdmin)) c];

  /// The member's own requests that are not live (pending, rejected, suspended).
  List<QuestionCommunity> get requests => [for (final c in home) if (!c.approved) c];
}

/// `PUT /communities/{slug}/join` -> `{slug, joined, members}`.
class CommunityJoin {
  const CommunityJoin({required this.slug, required this.joined, required this.members});

  factory CommunityJoin.fromJson(Json j) => CommunityJoin(slug: str(j['slug']),
    joined: boolean(j['joined']), members: integer(j['members']));

  final String slug;
  final bool joined;
  final int members;
}

/// One row of `GET /communities/{slug}/bans`; anonymous writers stay "Anonymous member".
class CommunityBan {
  const CommunityBan({required this.banId, this.displayName = '', this.reason = '', this.createdAt});

  factory CommunityBan.fromJson(Json j) => CommunityBan(banId: str(j['ban_id']),
    displayName: str(j['display_name']), reason: str(j['reason']), createdAt: date(j['created_at']));

  final String banId;
  final String displayName;
  final String reason;
  final DateTime? createdAt;
}

/// What the viewer may do on a question (`can`, full shape only).
class QuestionCan {
  const QuestionCan({this.answer = false, this.reply = false, this.edit = false, this.close = false,
    this.delete = false, this.vote = false, this.accept = false, this.follow = false,
    this.moderate = false});

  factory QuestionCan.fromJson(Json j) => QuestionCan(
    answer: boolean(j['answer']), reply: boolean(j['reply']), edit: boolean(j['edit']),
    close: boolean(j['close']), delete: boolean(j['delete']), vote: boolean(j['vote']),
    accept: boolean(j['accept']), follow: boolean(j['follow']), moderate: boolean(j['moderate']));

  /// [moderate]: the viewer is an admin of the question's community.
  final bool answer, reply, edit, close, delete, vote, accept, follow, moderate;
}

/// One question in a list (brief); [QuestionFull] adds the body and the thread.
class QuestionBrief {
  const QuestionBrief({required this.id, required this.title, this.excerpt = '',
    this.fields = const [], this.communities = const [], this.tags = const [], this.audience = 'members',
    this.groupName, this.anonymous = false, required this.author, this.status = 'open',
    this.answerCount = 0, this.score = 0, this.answered = false, this.createdAt,
    this.lastActivityAt, this.editedAt, this.myVote = 0, this.following = false,
    this.saved = false, this.mine = false, this.removedReason});

  factory QuestionBrief.fromJson(Json j) => QuestionBrief(
    id: str(j['id']), title: str(j['title']), excerpt: str(j['excerpt']),
    fields: strList(j['fields']), communities: _communities(j),
    tags: strList(j['tags']), audience: str(j['audience'], 'members'),
    groupName: j['group'] is Map ? strOrNull(obj(j['group'])['name']) : null,
    anonymous: boolean(j['anonymous']),
    author: QuestionAuthor.fromJson(obj(j['author'])),
    status: str(j['status'], 'open'), answerCount: integer(j['answer_count']),
    score: integer(j['score']), answered: boolean(j['answered']),
    createdAt: date(j['created_at']), lastActivityAt: date(j['last_activity_at']),
    editedAt: date(j['edited_at']), myVote: integer(j['my_vote']),
    following: boolean(j['following']), saved: boolean(j['saved']), mine: boolean(j['mine']),
    removedReason: strOrNull(j['removed_reason']));

  final String id;
  final String title;
  final String excerpt;

  /// Research fields (names) the question is tagged with.
  final List<String> fields;

  /// The question's community as a one-item list (empty when none).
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

  /// The viewer's private bookmark.
  final bool saved;
  final bool mine;
  final String? removedReason;

  QuestionCommunity? get community => communities.firstOrNull;
}

/// `community {slug, name}|null`, else the older `communities` list. Fields are not communities.
List<QuestionCommunity> _communities(Json j) {
  if (j['community'] is Map) {
    final c = QuestionCommunity.fromJson(obj(j['community']));
    return c.slug.isEmpty ? const [] : [c];
  }
  if (j.containsKey('community')) return const [];
  return [for (final x in objList(j['communities']).take(1))
    if (str(x['slug']).isNotEmpty) QuestionCommunity.fromJson(x)];
}

/// What the viewer may do on one post.
class PostCan {
  const PostCan({this.reply = false, this.edit = false, this.delete = false, this.vote = false,
    this.accept = false, this.moderate = false});

  factory PostCan.fromJson(Json j) => PostCan(reply: boolean(j['reply']), edit: boolean(j['edit']),
    delete: boolean(j['delete']), vote: boolean(j['vote']), accept: boolean(j['accept']),
    moderate: boolean(j['moderate']));

  final bool reply, edit, delete, vote, accept, moderate;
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
