/// Questions as `/v1/questions` returns them: authors, lists, a question page with its posts (`questions.dart`).
library;

import 'json_http.dart';
import 'questions_communities.dart';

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
    this.can = const QuestionCan(), this.postId, this.replyAnonymous});

  factory QuestionFull.fromJson(Json j) => QuestionFull(
    brief: QuestionBrief.fromJson(j), body: str(j['body']),
    acceptedPostId: strOrNull(j['accepted_post_id']), commentSort: str(j['comment_sort'], 'best'),
    answers: [for (final p in objList(j['answers'])) QuestionPost.fromJson(p)],
    replies: [for (final p in objList(j['replies'])) QuestionPost.fromJson(p)],
    can: QuestionCan.fromJson(obj(j['can'])), postId: strOrNull(j['post_id']),
    replyAnonymous: strOrNull(j['reply_anonymous']));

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

  /// How the viewer is already unnamed on this thread (`asker`, `replied` or null): a new post of theirs goes out
  /// anonymously unless they choose their name.
  final String? replyAnonymous;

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
