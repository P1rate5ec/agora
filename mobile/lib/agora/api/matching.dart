/// The optional parts of matching (`services/agora/modules/matching/{answers,overlap,recognition,colleagues}.py`). Each can
/// be switched off on the server, which then says so and the app shows nothing.
library;

import 'agora_models.dart' show MatchSuggestion;
import 'json_http.dart';

/// How far from the member's own field to look, when they have no wish.
const noDistancePreference = 3;

/// The member's own answers to the matching questions (`GET|PUT /v1/matching/answers`).
class MatchAnswers {
  const MatchAnswers({this.enabled = false, this.offers = const [], this.wants = const [], this.levels = const {},
    this.importance = const {}, this.distance = noDistancePreference, this.maxItems = 8, this.maxLength = 80});

  factory MatchAnswers.fromJson(Json j) {
    final limits = obj(j['limits']);
    int limit(String k, int fallback) => integer(limits[k]) > 0 ? integer(limits[k]) : fallback;
    final distance = integer(j['distance']);
    return MatchAnswers(enabled: boolean(j['enabled']), offers: strList(j['offers']), wants: strList(j['wants']),
      levels: {for (final e in obj(j['levels']).entries) e.key: str(e.value)},
      importance: {for (final e in obj(j['importance']).entries) e.key: str(e.value)},
      distance: distance >= 1 && distance <= 5 ? distance : noDistancePreference,
      maxItems: limit('items', 8), maxLength: limit('length', 80));
  }

  /// False when the server has the questions switched off: nothing about them is shown then.
  final bool enabled;
  final List<String> offers;
  final List<String> wants;

  /// Question (`offers`, `wants`, `importance`, `distance`) to `matching` | `shown` | `off`. A question the server
  /// does not name here is one it does not ask.
  final Map<String, String> levels;

  /// Wish as written to `low` | `normal` | `high`.
  final Map<String, String> importance;

  /// 1 (my own field) to 5 (as far as possible).
  final int distance;
  final int maxItems;
  final int maxLength;
}

/// "Let my co-authors recognise me" (`GET|PUT /v1/matching/recognition`).
class CoauthorRecognition {
  const CoauthorRecognition({this.enabled = false, this.recognised = true});

  factory CoauthorRecognition.fromJson(Json j) =>
    CoauthorRecognition(enabled: boolean(j['enabled']), recognised: j['recognised'] != false);

  /// False when the server does not offer the choice.
  final bool enabled;
  final bool recognised;
}

/// "Show what we have in common" on match cards about the member (`GET|PUT /v1/matching/overlap`).
class OverlapChoice {
  const OverlapChoice({this.enabled = false, this.shown = true});

  factory OverlapChoice.fromJson(Json j) => OverlapChoice(enabled: boolean(j['enabled']), shown: j['shown'] != false);

  /// False when the server does not offer the choice.
  final bool enabled;
  final bool shown;
}

/// "Tell me when new people fit my work" (`GET|PUT /v1/matching/new-fit`).
class NewFitNotice {
  const NewFitNotice({this.enabled = false, this.wanted = false});

  factory NewFitNotice.fromJson(Json j) => NewFitNotice(enabled: boolean(j['enabled']), wanted: boolean(j['wanted']));

  /// False when the server does not offer it.
  final bool enabled;
  final bool wanted;
}

/// One thing that helps when nobody is left to suggest.
class EmptyStep {
  const EmptyStep({required this.kind, required this.label, this.hint = '', this.path});

  factory EmptyStep.fromJson(Json j) => EmptyStep(kind: str(j['kind']), label: str(j['label']), hint: str(j['hint']),
    path: strOrNull(j['path']));

  final String kind, label, hint;

  /// A page of the website; null for an action.
  final String? path;
}

/// Why the suggestion list is empty, in the server's words (`GET /v1/matching/empty-state`).
class MatchEmptyState {
  const MatchEmptyState({required this.title, required this.text, this.facts = const [], this.steps = const []});

  factory MatchEmptyState.fromJson(Json j) => MatchEmptyState(title: str(j['title']), text: str(j['text']),
    facts: [for (final f in objList(j['facts'])) str(f['text'])],
    steps: [for (final s in objList(j['steps'])) EmptyStep.fromJson(s)]);

  final String title, text;
  final List<String> facts;
  final List<EmptyStep> steps;
}

class MatchingClient {
  const MatchingClient(this.http);

  final JsonHttp http;
  static const _m = '/v1/matching';

  Future<MatchAnswers> answers() async => MatchAnswers.fromJson(obj(await http.get('$_m/answers')));

  Future<MatchAnswers> saveAnswers({required List<String> offers, required List<String> wants,
      required Map<String, String> levels, Map<String, String>? importance, int? distance}) async =>
    MatchAnswers.fromJson(obj(await http.put('$_m/answers', body: {'offers': offers, 'wants': wants,
      'levels': levels, 'importance': ?importance, 'distance': ?distance})));

  /// People the member already publishes with and is not connected to; empty unless the server looks for them.
  Future<List<MatchSuggestion>> colleagues() async =>
    [for (final i in objList(obj(await http.get('$_m/colleagues'))['items'])) MatchSuggestion.fromJson(i)];

  Future<MatchEmptyState> emptyState() async {
    final j = obj(await http.get('$_m/empty-state', query: {'lang': 'en'}));
    if (str(j['title']).isEmpty) throw const FormatException('no reason given');
    return MatchEmptyState.fromJson(j);
  }

  Future<NewFitNotice> newFit() async {
    try {
      return NewFitNotice.fromJson(obj(await http.get('$_m/new-fit')));
    } on AgoraApiException catch (e) {
      if (e.statusCode == 404) return const NewFitNotice(); // a server from before the notice
      rethrow;
    }
  }

  Future<NewFitNotice> setNewFit(bool wanted) async =>
    NewFitNotice.fromJson(obj(await http.put('$_m/new-fit', body: {'wanted': wanted})));

  /// Undo one skip or save; the other person is never told.
  Future<void> unskip(String userId) => http.delete('$_m/suggestions/${Uri.encodeComponent(userId)}/skip');
  Future<void> unsave(String userId) => http.delete('$_m/suggestions/${Uri.encodeComponent(userId)}/save');

  /// Brings back everyone the member skipped.
  Future<void> unskipAll() => http.delete('$_m/skips');

  Future<CoauthorRecognition> recognition() async {
    try {
      return CoauthorRecognition.fromJson(obj(await http.get('$_m/recognition')));
    } on AgoraApiException catch (e) {
      if (e.statusCode == 404) return const CoauthorRecognition(); // a server from before the setting
      rethrow;
    }
  }

  Future<CoauthorRecognition> setRecognition(bool recognised) async =>
    CoauthorRecognition.fromJson(obj(await http.put('$_m/recognition', body: {'recognised': recognised})));

  Future<OverlapChoice> overlap() async {
    try {
      return OverlapChoice.fromJson(obj(await http.get('$_m/overlap')));
    } on AgoraApiException catch (e) {
      if (e.statusCode == 404) return const OverlapChoice(); // a server from before the setting
      rethrow;
    }
  }

  Future<OverlapChoice> setOverlap(bool shown) async =>
    OverlapChoice.fromJson(obj(await http.put('$_m/overlap', body: {'shown': shown})));
}
