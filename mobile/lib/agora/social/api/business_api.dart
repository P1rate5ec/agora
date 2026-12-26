/// `/v1/business`, the member's side (services/agora/modules/business/{router,service,outreach,intros}.py).
/// Organisation tools and plans are on the website; nothing here shows or takes a price.
library;

import 'common.dart';

const categories = {'hiring': 'Hiring', 'consulting': 'Consulting', 'advisory': 'Advisory',
  'beta_testing': 'Beta testing', 'research_partnership': 'Research partnership', 'pilot': 'Pilot projects'};

const stages = {'idea': 'Idea', 'pre_seed': 'Pre-seed', 'seed': 'Seed', 'series_a': 'Series A', 'growth': 'Growth',
  'established': 'Established'};

/// A brief's (slug, name) organisation comes with the list of all briefs, not with an organisation page.
class Brief {
  Brief(Json j) : id = str(j['id']), category = str(j['category']), title = str(j['title']), body = str(j['body']),
    compensation = str(j['compensation']), remote = boolean(j['remote']), raised = boolean(j['raised']),
    yours = boolean(j['yours']), matches = boolean(j['matches_my_fields']),
    orgName = strOrNull(obj(j['org'])['name']), orgSlug = strOrNull(obj(j['org'])['slug']);
  final String id, category, title, body, compensation;
  final bool remote, raised, yours, matches;
  final String? orgName, orgSlug;
}

class Org {
  Org(Json j) : slug = str(j['slug']), name = str(j['name']), kind = str(j['kind']), tagline = str(j['tagline']),
    about = str(j['about']), website = str(j['website']), location = str(j['location']),
    fields = strList(j['fields']), stage = str(j['stage']), lookingFor = strList(j['looking_for']),
    verified = boolean(j['verified']), openBriefs = j['open_briefs'] is int ? j['open_briefs'] as int : 0,
    briefs = [for (final b in objList(j['open_briefs'])) Brief(b)], myRole = strOrNull(j['my_role']);
  final String slug, name, kind, tagline, about, website, location, stage;
  final List<String> fields, lookingFor;
  final bool verified;
  final int openBriefs;
  final List<Brief> briefs;
  final String? myRole;
}

class MySeat {
  MySeat(Json j) : seatId = str(j['seat_id']), role = str(j['role']), accepted = boolean(j['accepted']),
    slug = str(j['slug']), name = str(j['name']);
  final String seatId, role, slug, name;
  final bool accepted;
}

class Hand {
  Hand(Json j) : id = str(j['id']), briefId = str(j['brief_id']), brief = str(j['brief']), org = str(j['org']),
    slug = strOrNull(j['slug']), status = str(j['status']), conversationId = strOrNull(j['conversation_id']);
  final String id, briefId, brief, org, status;
  final String? slug, conversationId;
}

class Intro {
  Intro(Json j) : id = str(j['id']), org = str(j['org']), slug = strOrNull(j['slug']),
    verified = boolean(j['verified']), category = str(j['category']), message = str(j['message']),
    status = str(j['status']), open = boolean(j['open']), conversationId = strOrNull(j['conversation_id']);
  final String id, org, category, message, status;
  final String? slug, conversationId;
  final bool verified, open;
}

class MyBusiness {
  MyBusiness(Json j) : seats = [for (final s in objList(j['orgs'])) MySeat(s)],
    hands = [for (final h in objList(j['hands'])) Hand(h)],
    intros = [for (final i in objList(j['intros'])) Intro(i)],
    categories = strList(obj(j['optin'])['categories']).toSet(), paused = boolean(obj(j['optin'])['paused']),
    muted = [for (final m in objList(obj(j['optin'])['muted'])) (str(m['slug']), str(m['name']))];
  final List<MySeat> seats;
  final List<Hand> hands;
  final List<Intro> intros;
  final Set<String> categories;
  final bool paused;

  /// (slug, name).
  final List<(String, String)> muted;
}

class BusinessApi {
  BusinessApi(this.http);
  final JsonHttp http;
  static const _v = '/v1/business';

  static const pageSize = 30;

  Future<List<Org>> directory({String q = '', String? kind, int offset = 0}) async => [
    for (final o in objList(await http.get('$_v/directory',
        query: {'q': q.isEmpty ? null : q, 'kind': kind, 'limit': pageSize, 'offset': offset}))) Org(o)];

  Future<Org> org(String slug) async => Org(obj(await http.get('$_v/orgs/${seg(slug)}')));

  /// [reason]: impersonation, scam, spam, harassment or other.
  Future<void> report(String slug, String reason, String details) =>
    http.post('$_v/orgs/${seg(slug)}/report', body: {'reason': reason, 'details': details});

  Future<List<Brief>> briefs({int offset = 0}) async => [for (final b in objList(await http.get('$_v/briefs',
    query: {'limit': pageSize, 'offset': offset}))) Brief(b)];

  Future<void> raiseHand(String briefId, String note) =>
    http.post('$_v/briefs/${seg(briefId)}/hands', body: {'note': note});
  Future<void> withdrawHand(String handId) => http.delete('$_v/hands/${seg(handId)}');

  Future<MyBusiness> me() async => MyBusiness(obj(await http.get('$_v/me')));
  Future<void> setOptIn(Set<String> wanted) => http.put('$_v/me/optin',
    body: {'categories': [for (final c in categories.keys) if (wanted.contains(c)) c], 'paused': false});
  Future<void> stopAll() => http.post('$_v/me/stop-all');
  Future<void> mute(String slug, bool muted) => http.post('$_v/me/muted', body: {'slug': slug, 'muted': muted});

  Future<void> answerIntro(String id, bool accept) =>
    http.post('$_v/intros/${seg(id)}/answer', body: {'accept': accept});
  Future<void> answerSeat(String seatId, bool accept) =>
    http.post('$_v/seats/${seg(seatId)}/answer', body: {'accept': accept});

  /// (organisation name, role) behind a code.
  Future<(String, String)> peekInvite(String code) async {
    final j = obj(await http.post('$_v/invites/peek', body: {'code': code}));
    return (str(j['org']), str(j['role']));
  }

  Future<String> redeemInvite(String code) async =>
    str(obj(await http.post('$_v/invites/redeem', body: {'code': code}))['slug']);
}
