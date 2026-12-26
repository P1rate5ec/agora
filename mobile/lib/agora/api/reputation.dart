/// Rank and Radiants (`services/agora/modules/reputation/router.py`). Names are final; numbers come from the server.
library;

import 'json_http.dart';

const rankTiers = ['Scholar', 'Encyclopedist', 'Psychohistorian', 'First Speaker', 'Bombadil'];
const rankLevels = ['Rama', 'Delta-V', 'Baxter', 'Axiom', 'Parallax'];

/// Step 1 to 25 as (tier, level), each counted from 0.
(int, int) rankParts(int step) => ((step.clamp(1, 25) - 1) ~/ 5, (step.clamp(1, 25) - 1) % 5);

String rankName(int step) {
  final (tier, level) = rankParts(step);
  return '${rankTiers[tier]} · ${rankLevels[level]}';
}

/// Who sees the rank: the server's levels in the web's words.
const rankVisibility = {'public': 'All members', 'connections': 'Connections only', 'private': 'Just me'};

class Rank {
  const Rank({this.name = '', this.step = 1, this.steps = 25, this.radiants = 0, this.parsecs = 0, this.nextAt,
    this.nextName, this.progress = 0});

  factory Rank.fromJson(Json j) => Rank(name: str(j['name']), step: integer(j['step']).clamp(1, 25),
    steps: integer(j['steps']) > 0 ? integer(j['steps']) : 25, radiants: integer(j['radiants']),
    parsecs: integer(j['parsecs']), nextAt: j['next_at'] == null ? null : integer(j['next_at']),
    nextName: strOrNull(j['next_name']), progress: number(j['progress']).clamp(0, 1).toDouble());

  final String name;
  final int step, steps, radiants, parsecs;

  /// Radiants the next step needs; null at the top.
  final int? nextAt;
  final String? nextName;
  final double progress;
}

class Radiants {
  const Radiants({this.post = 0, this.comment = 0, this.received = 0, this.given = 0, this.help = 0, this.total = 0});

  factory Radiants.fromJson(Json j) => Radiants(post: integer(j['post']), comment: integer(j['comment']),
    received: integer(j['awardee']), given: integer(j['awarder']), help: integer(j['help']), total: integer(j['total']));

  final int post, comment, received, given, help, total;
}

class Award {
  const Award({required this.id, required this.name, this.note = '', this.visible = true, this.revoked = false,
    this.createdAt});

  factory Award.fromJson(Json j) => Award(id: str(j['id']), name: str(j['name']), note: str(j['note']),
    visible: boolean(j['visible']), revoked: boolean(j['revoked']), createdAt: date(j['created_at']));

  final String id, name, note;
  final bool visible, revoked;
  final DateTime? createdAt;
}

/// One line of the member's own history: confirmed help or an award (votes are only counted).
class Credit {
  const Credit({required this.id, this.amount = 0, this.requested = 0, this.source = '', this.reversal = false,
    this.createdAt});

  factory Credit.fromJson(Json j) => Credit(id: str(j['id']), amount: integer(j['amount']),
    requested: integer(j['requested']), source: str(j['source_event']), reversal: boolean(j['reversal']),
    createdAt: date(j['created_at']));

  final String id, source;
  final int amount, requested;
  final bool reversal;
  final DateTime? createdAt;
}

const _sources = {
  'assists.accepted': 'An assist you gave was accepted',
  'interview.rated': 'Rated a good fit after an interview',
  'request.accepted': 'Connection made',
  'missingpiece.resolved': 'You supplied a missing piece',
  'referee.answered': 'Referee answer',
  'publishing.review_submitted': 'Peer review submitted',
  'outsidetesters.finding_accepted': 'Outside Testers finding accepted',
  'ledger.contribution_confirmed': 'Contribution confirmed',
  'award.peer': 'Peer award', 'award.prime_radiant': 'The Prime Radiant', 'award.vault': 'The Vault',
  'award.seldon_crisis': 'Seldon Crisis', 'award.whisper_ship': 'The Whisper-Ship',
  'awarder.peer': 'You gave a peer award',
};

/// Where a [Credit] came from, in words; an event this app does not know yet is said as it is.
String creditWords(String source) => _sources[source] ?? source.replaceAll(RegExp('[._]'), ' ');

class MyReputation {
  const MyReputation({this.rank = const Rank(), this.radiants = const Radiants(), this.recent = const [],
    this.awards = const [], this.awardsLeft = 0, this.months = 0, this.fields = const [], this.visibility = 'public',
    this.underReview = false});

  factory MyReputation.fromJson(Json j) {
    final settings = obj(j['settings']);
    return MyReputation(rank: Rank.fromJson(obj(j['rank'])), radiants: Radiants.fromJson(obj(j['radiants'])),
      recent: [for (final c in objList(j['recent'])) Credit.fromJson(c)],
      awards: [for (final a in objList(j['awards'])) Award.fromJson(a)], awardsLeft: integer(j['peer_awards_left']),
      months: integer(j['chronons']),
      fields: [for (final v in objList(j['vectors'])) (str(v['field']), number(v['share']))],
      visibility: str(settings['rank_visibility'], 'public'), underReview: boolean(settings['under_review']));
  }

  final Rank rank;
  final Radiants radiants;
  final List<Credit> recent;
  final List<Award> awards;
  final int awardsLeft, months;
  final List<(String, double)> fields;
  final String visibility;
  final bool underReview;
}

/// What others may see of a member's rank.
class PublicRank {
  const PublicRank({this.rank, this.radiants = const Radiants(), this.awards = const []});

  final Rank? rank;
  final Radiants radiants;
  final List<Award> awards;
}

class ReputationClient {
  const ReputationClient(this.http);

  final JsonHttp http;
  static const _r = '/v1/reputation';

  Future<MyReputation> me() async => MyReputation.fromJson(obj(await http.get('$_r/me')));

  /// Null when the member hides it, is under review, or has none.
  Future<PublicRank?> of(String userId) async {
    final j = obj(await http.get('$_r/user/${Uri.encodeComponent(userId)}'));
    if (!boolean(j['visible']) || j['rank'] is! Map) return null;
    return PublicRank(rank: Rank.fromJson(obj(j['rank'])), radiants: Radiants.fromJson(obj(j['radiants'])), awards: [
      for (final a in objList(j['awards'])) if (boolean(a['visible']) && !boolean(a['revoked'])) Award.fromJson(a)]);
  }

  /// Radiants each of the 25 steps needs, in order.
  Future<List<int>> ladder() async =>
    [for (final s in objList(obj(await http.get('$_r/ladder'))['steps'])) integer(s['radiants'])];

  Future<String> visibility() async => str(obj(await http.get('$_r/settings'))['rank_visibility'], 'public');

  Future<String> setVisibility(String level) async =>
    str(obj(await http.put('$_r/settings', body: {'rank_visibility': level}))['rank_visibility'], level);

  /// Whether what members do inside the group counts towards their reputation; only an admin may change it.
  Future<bool> groupRecognition(String group) async =>
    boolean(obj(await http.get('$_r/groups/${Uri.encodeComponent(group)}/recognition'))['recognition_enabled']);

  Future<bool> setGroupRecognition(String group, bool on) async => boolean(obj(await http.post(
    '$_r/groups/${Uri.encodeComponent(group)}/recognition', body: {'enabled': on}))['recognition_enabled']);

  Future<Award> showAward(String id, bool visible) async => Award.fromJson(obj(
    await http.post('$_r/awards/${Uri.encodeComponent(id)}/visibility', body: {'visible': visible})));

  /// Everything Agora holds about the member's reputation. Needs a recent sign-in.
  Future<Object?> export() => http.get('$_r/me/export');
}
