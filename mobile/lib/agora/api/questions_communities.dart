/// Communities of the questions forum (`/v1/questions/communities`, `questions.dart`).
library;

import 'json_http.dart';

/// Statuses of a community; only `approved` ones take questions and show in lists.
const communityStatuses = ['pending', 'approved', 'rejected', 'suspended'];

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
  const QuestionCommunity({this.id, required this.slug, required this.name, this.description = '',
    this.fields = const [], this.status = 'approved', this.members = 0, this.questions = 0,
    this.joined = false, this.role, this.fromProfile = false, this.reviewNote, this.rules = '',
    this.createdAt, this.banned = false, this.admins = const [], this.pendingEdit});

  factory QuestionCommunity.fromJson(Json j) => QuestionCommunity(id: strOrNull(j['id']),
    slug: str(j['slug']), name: str(j['name'], str(j['slug'])),
    description: str(j['description']), fields: strList(j['fields']),
    status: str(j['status'], 'approved'), members: integer(j['members']),
    questions: integer(j['questions']), joined: boolean(j['joined']),
    role: switch (strOrNull(j['role'])) { 'owner' => 'owner', 'admin' => 'admin', _ => null },
    fromProfile: boolean(j['from_profile']), reviewNote: strOrNull(j['review_note']),
    rules: str(j['rules']), createdAt: date(j['created_at']), banned: boolean(j['banned']),
    admins: [for (final a in objList(j['admins'])) CommunityAdmin.fromJson(a)],
    pendingEdit: CommunityEdit.fromJson(j['pending_edit']));

  /// Null in lists of an older server; only reporting needs it.
  final String? id;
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

  QuestionCommunity copyWith({bool? joined, int? members}) => QuestionCommunity(id: id, slug: slug, name: name,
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
