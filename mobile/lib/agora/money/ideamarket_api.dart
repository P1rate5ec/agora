/// Idea Market (`services/agora/modules/ideamarket/router.py`). The one-off payment two people can agree on is made on
/// the Agora website; everything else is here.
library;

import '../api/json_http.dart';

const _v = '/v1/ideamarket';
String _e(String s) => Uri.encodeComponent(s);

extension type IdeaTerms(Json j) {
  double get revenueShare => number(j['revenue_share_pct']);
  int get years => integer(j['years']);
  int? get cap => j['cap_minor'] == null ? null : integer(j['cap_minor']);
  bool get credit => j['credit'] != false;
  int? get creditShare => j['credit_share_pct'] == null ? null : integer(j['credit_share_pct']);
  int? get amount => j['amount_minor'] == null || integer(j['amount_minor']) == 0 ? null : integer(j['amount_minor']);
  String get currency => str(j['currency'], 'USD');
  String get note => str(j['note']);
}

extension type IdeaScores(Json j) {
  int get count => integer(j['count']);
  double? of(String aspect) => j[aspect] == null ? null : number(j[aspect]);
}

/// A score given or received (a received one carries no name).
extension type IdeaScore(Json j) {
  int get novelty => integer(j['novelty']);
  int get specificity => integer(j['specificity']);
  int get feasibility => integer(j['feasibility']);
  String get note => str(j['note']);

  /// False: about an earlier version of the teaser, so it no longer counts.
  bool get current => j['current'] != false;
}

extension type Idea(Json j) {
  String get id => str(j['id']);
  String get title => str(j['title'], 'Idea');
  String get teaser => str(j['teaser']);
  List<String> get fields => strList(j['fields']);
  IdeaScores get scores => IdeaScores(obj(j['scores']));
  String get status => str(j['status']);

  /// Only its owner knows of it: not posted on the market yet.
  bool get private => status == 'private';

  /// The server's note about patents, on the idea's own page.
  String? get publicWarning => strOrNull(j['public_warning']);
  IdeaTerms? get terms => j['terms'] is Map ? IdeaTerms(obj(j['terms'])) : null;
  String get ownerId => str(j['owner_id']);
  DateTime? get createdAt => date(j['created_at']);
  Json? get similar => j['prior_art'] is Map ? obj(j['prior_art']) : null;

  // On the idea's own page:
  String? get fullText => boolean(j['full_text_visible']) ? strOrNull(j['full_text']) : null;
  bool get mine => boolean(j['mine']);
  bool get matching => j['matching_enabled'] != false;
  IdeaScore? get myScore => j['my_score'] is Map ? IdeaScore(obj(j['my_score'])) : null;
  bool get canScore => boolean(j['can_score']);
  String get scoreBlock => str(j['score_block']);
}

extension type IdeaMatch(Json j) {
  String get id => str(j['id']);
  String get status => str(j['status']);
  String get ideaId => str(j['idea_id']);
  Idea? get idea => j['idea'] is Map ? Idea(obj(j['idea'])) : null;
  bool get owner => j['role'] == 'owner';
  String get otherId => str(owner ? j['builder_id'] : j['owner_id']);
  String get pitch => str(j['pitch']);
  IdeaTerms? get terms => j['terms'] is Map ? IdeaTerms(obj(j['terms'])) : null;
  bool get termsByMe => boolean(j['terms_by_me']);
  String get agreement => str(j['agreement']);
  String get agreementSha => str(j['agreement_sha256']);
  bool get ownerSigned => boolean(j['owner_signed']);
  bool get builderSigned => boolean(j['builder_signed']);
  bool get iSigned => owner ? ownerSigned : builderSigned;
  String? get overlapCheck => strOrNull(j['overlap_check']);
  Object? get overlap => j['overlap'];
  bool get overlapAvailable => j['overlap_available'] != false;
  String? get dealId => strOrNull(j['deal_id']);
  String get dealState => str(j['deal_state']);
  bool get paymentsAvailable => boolean(j['payments_available']);
  DateTime? get expiresAt => date(j['expires_at']);
  Json? get reads => j['reads'] is Map ? obj(j['reads']) : null;
  bool get isOpen => const ['invited', 'proposed', 'accepted'].contains(status);
}

/// `matching`: whether builders and owners can meet yet.
typedef IdeaPage = (List<Idea> items, String? next, bool matching);

class IdeaMarketApi {
  IdeaMarketApi(this.http);

  final JsonHttp http;

  static String _idea(String id) => '$_v/ideas/${_e(id)}';
  static String _match(String id) => '$_v/matches/${_e(id)}';

  Future<IdeaPage> ideas({String q = '', bool mine = false, bool forMe = false, String sort = 'new',
      String? cursor}) async {
    final j = obj(await http.get('$_v/ideas', query: {'q': q.isEmpty ? null : q, 'mine': mine ? true : null,
      'for_me': forMe ? true : null, 'sort': sort, 'cursor': cursor}));
    return ([for (final i in objList(j['items'])) Idea(i)], strOrNull(j['next_cursor']), j['matching_enabled'] != false);
  }

  Future<Idea> idea(String id) async => Idea(obj(await http.get(_idea(id))));

  /// The first passage the public part repeats from the sealed text, or null. The server stores nothing of it.
  Future<String?> leakCheck(String public, String fullText) async =>
    strOrNull(obj(await http.post('$_v/leak-check', body: {'public': public, 'full_text': fullText}))['copied']);

  /// Private unless [publish]; publishing needs [acknowledgeDisclosure]: the patent note was read and ticked.
  Future<Idea> create({required String title, required String teaser, required String fullText,
      required List<String> fields, required Json terms, bool confirmOverlap = false, bool publish = false,
      bool acknowledgeDisclosure = false}) async =>
    Idea(obj(await http.post('$_v/ideas', body: {'title': title, 'teaser': teaser, 'full_text': fullText,
      'fields': fields, 'terms': terms, if (confirmOverlap) 'confirm_public_overlap': true,
      if (publish) 'publish': true, if (acknowledgeDisclosure) 'acknowledge_disclosure': true})));

  /// The sealed text never changes.
  Future<Idea> edit(String id, {required String title, required String teaser, required List<String> fields,
      required Json terms, bool confirmOverlap = false, bool acknowledgeDisclosure = false}) async =>
    Idea(obj(await http.patch(_idea(id), body: {'title': title, 'teaser': teaser, 'fields': fields, 'terms': terms,
      if (confirmOverlap) 'confirm_public_overlap': true,
      if (acknowledgeDisclosure) 'acknowledge_disclosure': true})));
  Future<void> withdraw(String id) => http.post('${_idea(id)}/withdraw');
  Future<void> publish(String id, {required bool acknowledgeDisclosure}) =>
    http.post('${_idea(id)}/publish', body: {'acknowledge_disclosure': acknowledgeDisclosure});

  /// Back on the market; after a withdrawal it becomes public again and needs [acknowledgeDisclosure].
  Future<void> reopen(String id, {bool acknowledgeDisclosure = false}) =>
    http.post('${_idea(id)}/reopen', body: acknowledgeDisclosure ? {'acknowledge_disclosure': true} : null);
  Future<void> report(String id, String reason, String details) =>
    http.post('${_idea(id)}/report', body: {'reason': reason, 'details': details});
  Future<void> findSimilar(String id) => http.post('${_idea(id)}/prior-art');

  // ---- scores
  Future<void> score(String id, {required int novelty, required int specificity, required int feasibility,
      String note = ''}) =>
    http.post('${_idea(id)}/scores', body: {'novelty': novelty, 'specificity': specificity,
      'feasibility': feasibility, if (note.isNotEmpty) 'note': note});
  Future<void> removeScore(String id) => http.delete('${_idea(id)}/scores');
  Future<List<IdeaScore>> scoresReceived(String id) async =>
    [for (final s in objList(obj(await http.get('${_idea(id)}/scores'))['items'])) IdeaScore(s)];
  Future<List<(Idea, IdeaScore)>> scoresGiven() async =>
    [for (final s in objList(obj(await http.get('$_v/scores/mine'))['items']))
      (Idea(obj(s['idea'])), IdeaScore(obj(s['score'])))];

  // ---- matches
  /// People who may fit: (user id, why).
  Future<List<(String, String)>> builders(String id) async =>
    [for (final b in objList(obj(await http.get('${_idea(id)}/builders'))['items']))
      (str(b['user_id']), str(b['why']))];
  Future<void> invite(String id, String userId) => http.post('${_idea(id)}/invite', body: {'user_id': userId});
  Future<IdeaMatch> interest(String id, String pitch) async =>
    IdeaMatch(obj(await http.post('${_idea(id)}/interest', body: {'pitch': pitch})));
  Future<List<IdeaMatch>> matches({String? ideaId}) async =>
    [for (final m in objList(obj(await http.get('$_v/matches', query: {'mine': true, 'idea_id': ideaId}))['items']))
      IdeaMatch(m)];
  Future<IdeaMatch> match(String id) async => IdeaMatch(obj(await http.get(_match(id))));
  Future<void> accept(String id) => http.post('${_match(id)}/accept');
  Future<void> decline(String id) => http.post('${_match(id)}/decline');
  Future<void> stepBack(String id) => http.post('${_match(id)}/withdraw');

  /// Takes back the signatures given so far.
  Future<void> changeTerms(String id, Json terms) => http.post('${_match(id)}/terms', body: {'terms': terms});

  /// [agreementSha]: of the text on the signer's screen; the server refuses it when the text has changed since.
  Future<void> sign(String id, String agreementSha) =>
    http.post('${_match(id)}/sign', body: {'agreement_sha256': agreementSha});
  Future<void> overlap(String id, String existingWork) =>
    http.post('${_match(id)}/overlap', body: {'existing_work': existingWork});
}
