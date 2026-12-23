import 'json_http.dart';

/// Who can see a post, widest first (a reply can never be wider than the post it answers).
const feedAudiences = ['public', 'unlisted', 'private', 'direct'];

/// A photo or video on a post.
class FeedMedia {
  const FeedMedia({required this.id, this.type = 'image', required this.url, this.previewUrl = '',
    this.description = ''});

  factory FeedMedia.fromJson(Json j) => FeedMedia(id: str(j['id']), type: str(j['type'], 'image'), url: str(j['url']),
    previewUrl: str(j['preview_url']), description: str(j['description']));

  final String id;

  /// image | gifv | video | audio.
  final String type;
  final String url;
  final String previewUrl;

  /// The writer's description (ALT text).
  final String description;

  bool get isPhoto => type == 'image';
}

/// One reason a post was picked, with its part of the score (0 to 1).
class WhyReason {
  const WhyReason({required this.code, this.share = 0, this.fields = const [], this.tie});

  factory WhyReason.fromJson(Json j) => WhyReason(code: str(j['code']), share: number(j['share']),
    fields: strList(j['fields']), tie: strOrNull(j['tie']));

  final String code;
  final double share;

  /// The shared fields, for `field`.
  final List<String> fields;

  /// connection | group, for `tie`.
  final String? tie;
}

/// "Why this post?" (feed/foryou/explain.py): only from the member's own data and what they can already see.
class FeedWhy {
  const FeedWhy({required this.lead, this.reasons = const [], this.adjustments = const []});

  factory FeedWhy.fromJson(Json j) => FeedWhy(lead: str(j['lead']),
    reasons: [for (final r in objList(j['reasons'])) WhyReason.fromJson(r)],
    adjustments: [for (final a in objList(j['adjustments'])) str(a['code'])]);

  final String lead;

  /// Strongest first.
  final List<WhyReason> reasons;

  /// Codes of what ranked the post lower.
  final List<String> adjustments;
}

/// A post from `/v1/feed` (feed/service.py `enrich`, interactions.py `decorate`): the feed engine's status,
/// already filtered by Agora for this viewer (blocks, mutes, muted words, banned authors).
/// [text] is plain text (the server strips the engine's HTML).
class FeedStatus {
  const FeedStatus({required this.id, required this.accountId, required this.text,
    this.createdAt, this.replies = 0, this.reblogs = 0, this.favourites = 0, this.url,
    this.authorUserId, this.authorName, this.discussGroupId, this.visibility = 'public', this.inReplyToId,
    this.spoilerText = '', this.media = const [], this.favourited = false, this.reblogged = false,
    this.bookmarked = false, this.mine = false, this.reposted = false, this.repostedBy, this.why});

  factory FeedStatus.fromJson(Json j) {
    final author = j['author'] is Map ? obj(j['author']) : null;
    final booster = j['boosted_by'] is Map ? obj(j['boosted_by']) : null;
    return FeedStatus(
      id: str(j['id']),
      accountId: str(j['account_id']),
      text: str(j['text']),
      createdAt: date(j['created_at']),
      replies: integer(j['replies']),
      reblogs: integer(j['reblogs']),
      favourites: integer(j['favourites']),
      url: strOrNull(j['url']),
      authorUserId: author == null ? null : strOrNull(author['user_id']),
      authorName: author == null ? null : strOrNull(author['display_name']),
      discussGroupId: strOrNull(j['discuss_group_id']),
      visibility: str(j['visibility'], 'public'),
      inReplyToId: strOrNull(j['in_reply_to_id']),
      spoilerText: str(j['spoiler_text']),
      media: [for (final m in objList(j['media'])) FeedMedia.fromJson(m)],
      favourited: boolean(j['favourited']),
      reblogged: boolean(j['reblogged']),
      bookmarked: boolean(j['bookmarked']),
      mine: boolean(j['mine']),
      reposted: booster != null || strOrNull(j['timeline_id']) != null,
      repostedBy: booster == null ? null : strOrNull(booster['display_name']),
      why: j['why'] is Map ? FeedWhy.fromJson(obj(j['why'])) : null);
  }

  final String id;

  /// The feed engine's account id of the author.
  final String accountId;
  final String text;
  final DateTime? createdAt;
  final int replies;
  final int reblogs;
  final int favourites;
  final String? url;

  /// The author's Agora user id, when the author is an Agora member.
  final String? authorUserId;
  final String? authorName;
  final String? discussGroupId;

  /// One of [feedAudiences].
  final String visibility;
  final String? inReplyToId;

  /// Content warning: the post stays folded behind it until the reader opens it.
  final String spoilerText;
  final List<FeedMedia> media;

  /// This member's own state.
  final bool favourited;
  final bool reblogged;
  final bool bookmarked;

  /// Written by this member.
  final bool mine;

  /// Here because someone reposted it.
  final bool reposted;
  final String? repostedBy;

  /// For you only, and only when the server explains its picks.
  final FeedWhy? why;

  String get label => (authorName?.isNotEmpty ?? false) ? authorName! : 'Feed member';
  bool get canRepost => visibility == 'public' || visibility == 'unlisted';
}

/// One page of posts. `feedLinked` is false (and [items] empty) until the member connects their feed.
class FeedTimeline {
  const FeedTimeline({required this.items, this.feedLinked = true, this.nextMaxId, this.muted = false,
    this.explained = false, this.personalized = true, this.coldStart = false});

  factory FeedTimeline.fromJson(Object? body) {
    if (body is List) return FeedTimeline(items: [for (final i in objList(body)) FeedStatus.fromJson(i)]);
    final j = obj(body);
    return FeedTimeline(items: [for (final i in objList(j['items'])) FeedStatus.fromJson(i)],
      feedLinked: j['feed_linked'] != false, nextMaxId: strOrNull(j['next_max_id']), muted: boolean(j['muted']),
      explained: j['ranker'] == 'personal', personalized: j['personalized'] != false,
      coldStart: boolean(j['cold_start']));
  }

  final List<FeedStatus> items;
  final bool feedLinked;

  /// Cursor of the next page; null at the end. A page can be short, or empty, while this is still set.
  final String? nextMaxId;

  /// A member's own posts: the viewer muted them.
  final bool muted;

  /// For you: the server ranks for this member and says why each post was picked.
  final bool explained;
  final bool personalized;

  /// For you is on, but the profile says too little to pick with.
  final bool coldStart;
}

/// A post with the replies above and below it that this member may see.
class FeedThread {
  const FeedThread({required this.status, this.ancestors = const [], this.descendants = const []});

  factory FeedThread.fromJson(Json j) => FeedThread(status: FeedStatus.fromJson(obj(j['status'])),
    ancestors: [for (final s in objList(j['ancestors'])) FeedStatus.fromJson(s)],
    descendants: [for (final s in objList(j['descendants'])) FeedStatus.fromJson(s)]);

  final FeedStatus status;
  final List<FeedStatus> ancestors;
  final List<FeedStatus> descendants;
}

/// Counters and own state after a like, repost or save.
class FeedPostState {
  const FeedPostState({this.favourited = false, this.reblogged = false, this.bookmarked = false,
    this.favourites = 0, this.reblogs = 0});

  factory FeedPostState.fromJson(Json j) => FeedPostState(favourited: boolean(j['favourited']),
    reblogged: boolean(j['reblogged']), bookmarked: boolean(j['bookmarked']),
    favourites: integer(j['favourites']), reblogs: integer(j['reblogs']));

  final bool favourited, reblogged, bookmarked;
  final int favourites, reblogs;
}

/// Home feed choices (`GET|PUT /v1/feed/preferences`).
class FeedPrefs {
  const FeedPrefs({this.homeDefault = 'following', this.personalize = true, this.learnFromActivity = false,
    this.recommendable = false, this.recommendableLocked = false, this.personal = false, this.learned = 0});

  factory FeedPrefs.fromJson(Json j) {
    final s = obj(j['signals']);
    return FeedPrefs(homeDefault: str(j['home_default'], 'following'), personalize: boolean(j['personalize']),
      learnFromActivity: boolean(j['learn_from_activity']), recommendable: boolean(j['recommendable']),
      recommendableLocked: boolean(j['recommendable_locked']), personal: j['ranker'] == 'personal',
      learned: integer(s['less']) + integer(s['more']) + integer(s['liked']) + integer(s['saved']));
  }

  /// `following` or `for_you`.
  final String homeDefault;
  final bool personalize;
  final bool learnFromActivity;
  final bool recommendable;
  final bool recommendableLocked;

  /// The server runs the personal ranker, so the choices about it apply.
  final bool personal;

  /// How many notes For you keeps from this member's feedback, likes and saves.
  final int learned;
}

/// Someone to follow, from `GET /v1/feed/suggestions`.
class SuggestedPerson {
  const SuggestedPerson({required this.userId, required this.name, this.why = ''});

  factory SuggestedPerson.fromJson(Json j) =>
    SuggestedPerson(userId: str(j['user_id']), name: str(j['display_name'], 'Member'), why: str(j['why']));

  final String userId;
  final String name;
  final String why;
}

/// A discussion group the member is not in yet.
class SuggestedGroup {
  const SuggestedGroup({required this.id, required this.name, this.statusId});

  factory SuggestedGroup.fromJson(Json j) => SuggestedGroup(id: str(j['group_id']), statusId: strOrNull(j['status_id']),
    // The stored name carries its kind ("Priors (discuss)"); members see the name.
    name: str(j['name']).replaceFirst(RegExp(r'\s*\((discuss|discussion)\)\s*$', caseSensitive: false), ''));

  final String id;
  final String name;

  /// The post it discusses: joining goes through that post.
  final String? statusId;
}

class FeedSuggestions {
  const FeedSuggestions({this.people = const [], this.groups = const []});

  factory FeedSuggestions.fromJson(Json j) => FeedSuggestions(
    people: [for (final p in objList(j['people'])) SuggestedPerson.fromJson(p)],
    groups: [for (final g in objList(j['groups'])) SuggestedGroup.fromJson(g)]);

  final List<SuggestedPerson> people;
  final List<SuggestedGroup> groups;
  bool get isEmpty => people.isEmpty && groups.isEmpty;
}
