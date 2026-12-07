import 'package:flutter/foundation.dart';

import '../api/json_http.dart';

/// Modules that are on at launch (the founder, 2026-12-07: profile -> discovery/matching -> connect
/// request -> connection -> group + feed + chat). Mirrors the server's core list.
const coreFeatures = <String>{
  'account', 'bridge', 'feed', 'governance', 'groups', 'integrations', 'matching', 'meet',
  'moderation', 'notifications', 'profile', 'requests', 'search', 'security', 'staffaudit',
  'support', 'tripwire',
};

/// Non-core modules the phone has screens for (names = server module names, as in
/// web/src/lib/features.ts). Each is shown only when the server says it is enabled.
abstract final class Feature {
  static const overMyShoulder = 'overmyshoulder';
  static const secondOpinion = 'secondopinion';
  static const missingPiece = 'missingpiece';
  static const coldRead = 'coldread';
  static const frontDesk = 'frontdesk';
  static const vault = 'vault';
  static const assists = 'assists';
  static const agents = 'agents';
  static const bots = 'bots';
  static const workspaces = 'workspaces';
  static const payments = 'payments';
  static const escrow = 'escrow';

  /// Tiles in the Tools screen; the Tools button is hidden when none is enabled.
  static const tools = {overMyShoulder, secondOpinion, missingPiece, coldRead, frontDesk, vault,
    workspaces, payments, escrow};
}

/// Which features this member may see, from `GET /v1/features`.
///
/// Fail safe: until the answer arrives, when the endpoint is missing (older server), or on
/// any error, only [coreFeatures] are on. Hiding here is presentation only; the server
/// switches non-core routes off itself.
class LaunchFeatures extends ChangeNotifier {
  LaunchFeatures(this.http);

  final JsonHttp http;
  Set<String> _enabled = coreFeatures;

  Set<String> get enabled => _enabled;

  bool isOn(String feature) => _enabled.contains(feature);

  bool anyOn(Iterable<String> features) => features.any(_enabled.contains);

  Future<void> refresh() async {
    Set<String> next;
    try {
      next = {...coreFeatures, ...parseEnabledFeatures(await http.get('/v1/features'))};
    } on Object catch (e) {
      debugPrint('Agora features: core only ($e)');
      next = coreFeatures;
    }
    _set(next);
  }

  /// Sign-out: forget the previous member's features.
  void reset() => _set(coreFeatures);

  void _set(Set<String> next) {
    if (setEquals(next, _enabled)) return;
    _enabled = next;
    notifyListeners();
  }
}

/// Accepts the shapes a features endpoint plausibly returns: a list of names; a list of
/// `{name|key|module|slug, enabled}` objects; `{features|enabled|modules: <list or map>}`;
/// or a map of name -> bool. Anything else yields an empty set (core only).
Set<String> parseEnabledFeatures(Object? body) {
  Set<String> fromList(List<Object?> l) => {
    for (final e in l)
      if (e is String) e
      else if (e is Map && e['enabled'] != false)
        if ((e['name'] ?? e['key'] ?? e['module'] ?? e['slug']) case final String n) n,
  };
  Set<String> fromMap(Map<Object?, Object?> m) => {
    for (final e in m.entries)
      if (e.key is String && (e.value == true || (e.value is Map && (e.value as Map)['enabled'] == true)))
        e.key as String,
  };
  if (body is List) return fromList(body);
  if (body is Map) {
    for (final k in const ['features', 'enabled', 'modules']) {
      final v = body[k];
      if (v is List) return fromList(v);
      if (v is Map) return fromMap(v);
    }
    return fromMap(body);
  }
  return {};
}
