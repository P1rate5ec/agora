/// `/v1/tickles` (services/agora/modules/tickles/{router,views,meter}.py).
library;

import 'common.dart';

const reportReasons = ['spam', 'harassment', 'hate', 'sexual', 'violence', 'self_harm', 'impersonation', 'scam',
  'minor', 'other'];

class CanonEntry {
  CanonEntry(Json j) : id = str(j['id']), position = integer(j['position']), text = str(j['text']),
    authorName = strOrNull(j['author_name']), byAgent = boolean(j['by_agent']), branchId = strOrNull(j['branch_id']),
    removed = boolean(j['removed']), hidden = boolean(j['hidden']), history = [
      for (final h in objList(j['history'])) str(h['text'])];

  final String id, text;
  final int position;
  final String? authorName, branchId;
  final bool byAgent, removed, hidden;

  /// Earlier wordings, oldest first.
  final List<String> history;

  String get shown => removed ? 'This entry was removed.' : hidden ? 'Hidden: you blocked its author.' : text;
}

class TickleBranch {
  TickleBranch(Json j) : id = str(j['id']), name = str(j['name']), fromCanonId = str(j['from_canon_id']);
  final String id, name, fromCanonId;
}

class Evidence {
  Evidence(Json j) : id = str(j['id']), url = str(j['url']), title = str(j['title']), note = str(j['note']),
    direction = str(j['direction']), addedBy = str(j['added_by']), holds = integer(j['holds']),
    weak = integer(j['weak']), myVerdict = strOrNull(j['my_verdict']);
  final String id, url, title, note, direction, addedBy;
  final int holds, weak;
  final String? myVerdict;
}

class Tickle {
  Tickle(Json j) : id = str(j['id']), title = str(j['title']), premise = str(j['premise']), kind = str(j['kind']),
    visibility = str(j['visibility']), groupName = strOrNull(j['group_name']), isMember = boolean(j['is_member']),
    archived = boolean(j['archived']) || str(j['status']) == 'archived',
    canon = [for (final c in objList(j['canon'])) CanonEntry(c)],
    branches = [for (final b in objList(j['branches'])) TickleBranch(b)],
    threshold = integer(j['threshold']), memberCount = integer(j['member_count']),
    median = obj(j['reality_meter'])['median'] == null ? null : number(obj(j['reality_meter'])['median']),
    ratings = integer(obj(j['reality_meter'])['count']),
    myRating = j['my_rating'] == null ? null : integer(j['my_rating']),
    evidence = [for (final e in objList(j['evidence'])) Evidence(e)],
    canonTotal = integer(j['canon_total']), canonNext = j['canon_next'] == null ? null : integer(j['canon_next']);

  final String id, title, premise, kind, visibility;
  final String? groupName;
  final bool isMember, archived;
  /// The first page of the canon; [canonNext] is where the next one starts (null when this is all of it).
  final List<CanonEntry> canon;
  final int canonTotal;
  final int? canonNext;
  final List<TickleBranch> branches;
  final int threshold, memberCount, ratings;
  final double? median;
  final int? myRating;
  final List<Evidence> evidence;

  String get kindLabel => tickleKinds[kind] ?? kind;
}

const tickleKinds = {'hypothetical': 'Hypothetical', 'worldbuilding': 'World-building',
  'scifi_real': 'Is sci-fi becoming real?'};

class Proposal {
  Proposal(Json j) : id = str(j['id']), text = str(j['text']), status = str(j['status']),
    closeReason = strOrNull(j['close_reason']), byAgent = boolean(j['by_agent']),
    proposerName = strOrNull(j['proposer_name']), branchName = strOrNull(j['branch_name']),
    fork = j['parent_canon_id'] != null, rewrite = j['replaces_canon_id'] != null, yes = integer(j['yes']),
    no = integer(j['no']), threshold = integer(j['threshold']), myVote = strOrNull(j['my_vote']),
    expiresAt = date(j['expires_at']), canVote = boolean(j['can_vote']), mine = boolean(j['mine']),
    version = strOrNull(j['version']), entryPosition = j['entry_position'] == null ? null : integer(j['entry_position']);
  final String id, text, status;
  final String? closeReason, proposerName, branchName, myVote;

  /// Of the words shown; sent with a vote, so it cannot land on words edited meanwhile.
  final String? version;

  /// Which canon entry a fork or a rewrite is about.
  final int? entryPosition;
  final bool byAgent, fork, rewrite, canVote, mine;
  final int yes, no, threshold;
  final DateTime? expiresAt;
}

class TicklesApi {
  TicklesApi(this.http);
  final JsonHttp http;
  static const _v = '/v1/tickles';

  Future<List<Tickle>> list() async => [for (final t in objList(obj(await http.get(_v))['items'])) Tickle(t)];

  Future<Tickle> get(String id) async => Tickle(obj(await http.get('$_v/${seg(id)}')));

  Future<Tickle> create({required String groupId, required String title, required String premise,
      required String kind, required String visibility}) async => Tickle(obj(await http.post(_v, body: {
        'group_id': groupId, 'title': title, 'premise': premise, 'kind': kind, 'visibility': visibility})));

  /// A page of proposals and the offset of the next one (null on the last).
  Future<(List<Proposal>, int?)> proposals(String id, {int offset = 0}) async {
    final j = obj(await http.get('$_v/${seg(id)}/proposals', query: {'limit': 50, 'offset': offset}));
    return ([for (final p in objList(j['items'])) Proposal(p)],
      j['next_offset'] == null ? null : integer(j['next_offset']));
  }

  Future<void> propose(String id, String text, {String? parentCanonId, String? branchId, String? branchName,
      String? replacesCanonId}) => http.post('$_v/${seg(id)}/proposals', body: {
    'text': text, 'parent_canon_id': ?parentCanonId, 'branch_id': ?branchId, 'branch_name': ?branchName,
    'replaces_canon_id': ?replacesCanonId});

  Future<void> editProposal(String pid, String text) => http.put('$_v/proposals/${seg(pid)}', body: {'text': text});

  Future<void> withdraw(String pid) => http.post('$_v/proposals/${seg(pid)}/withdraw');

  /// The canon after [after] (an entry's position).
  Future<(List<CanonEntry>, int?)> canon(String id, int after) async {
    final j = obj(await http.get('$_v/${seg(id)}/canon', query: {'after': after, 'limit': 100}));
    return ([for (final c in objList(j['items'])) CanonEntry(c)],
      j['next_after'] == null ? null : integer(j['next_after']));
  }

  /// [vote]: yes, no or clear. [version]: of the words the voter read.
  Future<void> vote(String pid, String vote, [String? version]) =>
    http.post('$_v/proposals/${seg(pid)}/vote', body: {'vote': vote, 'version': ?version});

  Future<void> rate(String id, int score) => http.post('$_v/${seg(id)}/reality', body: {'score': score});

  Future<void> addEvidence(String id, {required String url, required String title, required String note,
      required String direction}) => http.post('$_v/${seg(id)}/evidence',
    body: {'url': url, 'title': title, 'note': note, 'direction': direction});

  Future<void> weigh(String eid, String verdict) =>
    http.post('$_v/evidence/${seg(eid)}/verdict', body: {'verdict': verdict});

  Future<void> dropEvidence(String eid) => http.delete('$_v/evidence/${seg(eid)}');

  /// [target]: tickle, proposal, canon or evidence.
  Future<void> report(String target, String targetId, String reason, String details) => http.post('$_v/report',
    body: {'target': target, 'target_id': targetId, 'reason': reason, 'details': details});
}
