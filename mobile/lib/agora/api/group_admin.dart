/// Running a group from the phone: settings, members, bans, join requests and their interviews, invitations
/// and invite links. Shapes read from `services/agora/modules/{groups,requests}/` on 2026-12-23.
library;

import 'json_http.dart';

/// Someone asking to join (`GET /v1/groups/{id}/join-requests`).
class JoinRequest {
  const JoinRequest({required this.id, required this.userId, this.displayName = 'Member', this.note = '',
    this.createdAt, this.wasRemoved = false});

  factory JoinRequest.fromJson(Json j) => JoinRequest(id: str(j['id']), userId: str(j['user_id']),
    displayName: str(j['display_name'], 'Member'), note: str(j['note']), createdAt: date(j['created_at']),
    wasRemoved: boolean(j['was_removed']));

  final String id;
  final String userId;
  final String displayName;
  final String note;
  final DateTime? createdAt;

  /// This person was in the group before and an admin removed them.
  final bool wasRemoved;
}

/// A person row: a banned person, or a connection who can be invited.
class PersonRow {
  const PersonRow({required this.userId, this.displayName = 'Member', this.conversationId});

  factory PersonRow.fromJson(Json j) => PersonRow(userId: str(j['user_id']),
    displayName: str(j['display_name'], 'Member'), conversationId: strOrNull(j['conversation_id']));

  final String userId;
  final String displayName;

  /// The private chat with this connection, when it is open.
  final String? conversationId;
}

/// An invite link (`GET|POST /v1/groups/{id}/links`).
class InviteLink {
  const InviteLink({required this.id, this.token = '', this.path = '', this.expiresAt, this.maxUses, this.uses = 0,
    this.status = 'active'});

  factory InviteLink.fromJson(Json j) => InviteLink(id: str(j['id']), token: str(j['token']), path: str(j['path']),
    expiresAt: date(j['expires_at']), maxUses: j['max_uses'] == null ? null : integer(j['max_uses']),
    uses: integer(j['uses']), status: str(j['status'], 'active'));

  final String id;
  final String token;

  /// Page on the website that opens it (`/join/<token>`).
  final String path;
  final DateTime? expiresAt;

  /// Null: no limit.
  final int? maxUses;
  final int uses;

  /// active | revoked | expired | used_up.
  final String status;

  bool get active => status == 'active';
}

/// What a link or public group shows before joining.
class JoinPreview {
  const JoinPreview({this.status = 'active', this.groupId, this.name = '', this.description = '',
    this.memberCount = 0, this.myState = 'none'});

  factory JoinPreview.fromJson(Json j) {
    final g = j['group'] is Map ? obj(j['group']) : null;
    return JoinPreview(status: str(j['status'], 'active'), groupId: g == null ? null : str(g['id']),
      name: str(g?['name']), description: str(g?['description']), memberCount: integer(g?['member_count']),
      myState: str(j['my_state'], 'none'));
  }

  /// active | revoked | expired | used_up | not_allowed | ...
  final String status;
  final String? groupId;
  final String name;
  final String description;
  final int memberCount;
  final String myState;

  bool get canJoin => status == 'active' && groupId != null;
}

/// A group interview with someone who asked to join (`GET /v1/requests/interviews`, kind `group`).
class GroupInterview {
  const GroupInterview({required this.id, required this.newcomerId, this.conversationId, this.callUrl});

  factory GroupInterview.fromJson(Json j) => GroupInterview(id: str(j['id']), newcomerId: str(j['newcomer_id']),
    conversationId: strOrNull(j['conversation_id']), callUrl: strOrNull(j['jitsi_url']));

  final String id;
  final String newcomerId;
  final String? conversationId;
  final String? callUrl;
}

/// The member's own standing with a group (`GET /v1/groups/memberships/mine`).
class GroupStanding {
  const GroupStanding({required this.groupId, this.groupName = 'A group', this.state = 'none'});

  factory GroupStanding.fromJson(Json j) => GroupStanding(groupId: str(j['group_id']),
    groupName: str(j['group_name'], 'A group'), state: str(j['state'], 'none'));

  final String groupId;
  final String groupName;

  /// member | invited | pending | removed | banned | none.
  final String state;
}

class GroupAdminClient {
  GroupAdminClient(this.http);

  final JsonHttp http;
  static const _v = '/v1';

  static String _g(String id) => '$_v/groups/${Uri.encodeComponent(id)}';
  static String _id(String id) => Uri.encodeComponent(id);

  Future<List<GroupStanding>> standing() async =>
    [for (final g in objList(await http.get('$_v/groups/memberships/mine'))) GroupStanding.fromJson(g)];

  // ---- settings -----------------------------------------------------------

  Future<void> update(String groupId, {String? name, String? description, String? visibility, int? maxMembers}) =>
    http.patch(_g(groupId), body: {'name': ?name, 'description': ?description, 'visibility': ?visibility,
      'max_members': ?maxMembers});

  Future<void> archive(String groupId) => http.post('${_g(groupId)}/archive');

  // ---- members and bans ---------------------------------------------------

  /// [role]: `admin` or `member`.
  Future<void> setRole(String groupId, String userId, String role) =>
    http.put('${_g(groupId)}/members/${_id(userId)}/role', body: {'role': role});

  Future<void> removeMember(String groupId, String userId) =>
    http.delete('${_g(groupId)}/members/${_id(userId)}');

  Future<List<PersonRow>> bans(String groupId) async =>
    [for (final b in objList(await http.get('${_g(groupId)}/bans'))) PersonRow.fromJson(b)];

  Future<void> ban(String groupId, String userId) => http.post('${_g(groupId)}/bans', body: {'user_id': userId});

  Future<void> unban(String groupId, String userId) => http.delete('${_g(groupId)}/bans/${_id(userId)}');

  // ---- join requests and interviews ---------------------------------------

  Future<List<JoinRequest>> joinRequests(String groupId) async =>
    [for (final r in objList(await http.get('${_g(groupId)}/join-requests'))) JoinRequest.fromJson(r)];

  Future<void> approve(String groupId, String requestId) =>
    http.post('${_g(groupId)}/join-requests/${_id(requestId)}/approve');

  Future<void> decline(String groupId, String requestId) =>
    http.post('${_g(groupId)}/join-requests/${_id(requestId)}/decline');

  Future<List<GroupInterview>> openInterviews(String groupId) async => [
    for (final i in objList(await http.get('$_v/requests/interviews')))
      if (str(i['kind']) == 'group' && str(i['group_id']) == groupId && str(i['status']) != 'closed')
        GroupInterview.fromJson(i)];

  Future<void> startInterview(String groupId, String newcomerId) => http.post('$_v/requests/group-interviews',
    body: {'group_id': groupId, 'newcomer_id': newcomerId});

  /// How the members rated the newcomer: (yes, no) counts only.
  Future<(int, int)> interviewRatings(String interviewId) async {
    final j = obj(await http.get('$_v/requests/group-interviews/${_id(interviewId)}/ratings'));
    return (integer(j['yes']), integer(j['no']));
  }

  Future<void> decideInterview(String interviewId, {required bool admit}) =>
    http.post('$_v/requests/group-interviews/${_id(interviewId)}/decide', body: {'admit': admit});

  // ---- invitations and links ----------------------------------------------

  Future<List<PersonRow>> connections() async => [
    for (final c in objList(await http.get('$_v/requests/connections', query: {'detail': true}))) PersonRow.fromJson(c)];

  Future<void> invite(String groupId, String userId) =>
    http.post('${_g(groupId)}/invites', body: {'user_id': userId});

  Future<List<InviteLink>> links(String groupId) async =>
    [for (final l in objList(await http.get('${_g(groupId)}/links'))) InviteLink.fromJson(l)];

  Future<InviteLink> createLink(String groupId, {required int maxUses, required int hours}) async =>
    InviteLink.fromJson(obj(await http.post('${_g(groupId)}/links',
      body: {'max_uses': maxUses, 'expires_in_hours': hours})));

  Future<void> revokeLink(String groupId, String linkId) => http.delete('${_g(groupId)}/links/${_id(linkId)}');

  Future<JoinPreview> linkPreview(String token) async =>
    JoinPreview.fromJson(obj(await http.get('$_v/groups/links/${_id(token)}')));

  /// A group someone shared by its plain address: what it is, before asking to join.
  Future<JoinPreview> groupPreview(String groupId) async {
    final j = obj(await http.get('${_g(groupId)}/preview'));
    return JoinPreview.fromJson(j['group'] is Map ? j : {'group': j, 'my_state': j['my_state']});
  }

  /// A member's own post about the group's work (`POST /v1/feed/groups/{id}/share-summary`).
  Future<void> shareUpdate(String groupId, String text, {required String visibility}) =>
    http.post('$_v/feed/groups/${_id(groupId)}/share-summary', body: {'text': text, 'visibility': visibility});

  /// Joins through a link; returns the group's id.
  Future<String> acceptLink(String token) async =>
    str(obj(await http.post('$_v/groups/links/${_id(token)}/accept'))['group_id']);
}
