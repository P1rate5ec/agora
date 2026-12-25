/// The member's own papers and where they come from (`services/agora/modules/integrations`): verified ones through an
/// ORCID sign-in, or unverified ones from an author page the member says is theirs.
library;

import 'json_http.dart';

/// One paper of the member's.
class Paper {
  const Paper({required this.title, this.year, this.doi, this.verified = false});

  factory Paper.fromJson(Json j) => Paper(title: str(j['title']), year: integer(j['year']) > 0 ? integer(j['year']) : null,
    doi: strOrNull(j['doi']), verified: boolean(j['verified']));

  final String title;
  final int? year;
  final String? doi;

  /// Imported with the ORCID iD from the member's own ORCID sign-in.
  final bool verified;
}

/// An author page found by name. Every word is another service's text: shown as text only.
class AuthorPage {
  const AuthorPage({required this.id, this.name = '', this.orcid, this.works = 0, this.institution = '',
    this.topics = const []});

  factory AuthorPage.fromJson(Json j) => AuthorPage(id: str(j['id']), name: str(j['display_name']),
    orcid: strOrNull(j['orcid']), works: integer(j['works_count']), institution: str(j['institution']),
    topics: strList(j['topics']));

  final String id;
  final String name;
  final String? orcid;
  final int works;
  final String institution;
  final List<String> topics;
}

/// The author page or iD the member picked. Never checked, so never called theirs.
class LinkedIdentity {
  const LinkedIdentity({required this.accountId, this.name = ''});

  factory LinkedIdentity.fromJson(Json j) =>
    LinkedIdentity(accountId: str(j['account_id']), name: str(j['display_name']));

  final String accountId;
  final String name;
}

class VerifiedImport {
  const VerifiedImport({required this.count, this.failed = const [], this.papers = const []});

  factory VerifiedImport.fromJson(Json j) => VerifiedImport(
    count: obj(j['imported']).values.fold(0, (n, v) => n + integer(v)), failed: obj(j['errors']).keys.toList(),
    papers: [for (final w in objList(j['works'])) Paper.fromJson(w)]);

  final int count;

  /// The sources that did not answer.
  final List<String> failed;
  final List<Paper> papers;
}

class PapersClient {
  const PapersClient(this.http);

  final JsonHttp http;
  static const _i = '/v1/integrations';

  Future<List<Paper>> mine() async => [for (final w in objList(await http.get('$_i/works'))) Paper.fromJson(w)];

  /// The ORCID iD of the member's ORCID sign-in; null without one.
  Future<String?> verifiedOrcid() async {
    final j = obj(await http.get('$_i/verified'));
    return boolean(j['available']) ? strOrNull(j['orcid']) : null;
  }

  Future<VerifiedImport> importVerified({bool openAlex = true}) async => VerifiedImport.fromJson(obj(
    await http.post('$_i/verified-import', body: {'sources': ['orcid', if (openAlex) 'openalex']})));

  Future<LinkedIdentity?> identity() async {
    final claim = obj(await http.get('$_i/identity'))['claim'];
    return claim is Map ? LinkedIdentity.fromJson(obj(claim)) : null;
  }

  Future<List<AuthorPage>> searchAuthors(String name) async => [
    for (final a in objList(obj(await http.get('$_i/identity/search', query: {'q': name}))['results']))
      AuthorPage.fromJson(a)];

  /// Imports the papers of an ORCID iD or author page; how many. The tap that starts this is the member's consent.
  Future<int> claim(String identity, {String name = ''}) async => integer(obj(await http.post('$_i/identity/claim',
    body: {'consent': true, 'identity': identity, 'display_name': name}))['imported']);

  Future<void> removeIdentity() => http.delete('$_i/identity');
}

/// "0000-0002-1825-0097" from an iD or its web address, checked by its last character; null when it is not one.
/// The server checks again.
String? normaliseOrcid(String raw) {
  final m = RegExp(r'^(?:https?://orcid\.org/)?(\d{4})-?(\d{4})-?(\d{4})-?(\d{3}[\dXx])$').firstMatch(raw.trim());
  if (m == null) return null;
  final digits = '${m[1]}${m[2]}${m[3]}${m[4]}'.toUpperCase();
  var total = 0;
  for (final c in digits.substring(0, 15).split('')) {
    total = (total + int.parse(c)) * 2;
  }
  final check = (12 - total % 11) % 11;
  if ((check == 10 ? 'X' : '$check') != digits[15]) return null;
  return [for (var i = 0; i < 16; i += 4) digits.substring(i, i + 4)].join('-');
}

/// An author page of the research index, typed or pasted; null when it is not one.
String? normaliseAuthorId(String raw) =>
  RegExp(r'^(?:https?://openalex\.org/)?(A\d{3,15})$').firstMatch(raw.trim())?[1];
