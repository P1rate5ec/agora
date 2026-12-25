/// Typed clients for the tools that are switched on in waves. The larger tools have their own client file
/// (`*_api.dart`), reached from here; the small ones are matched to
/// `services/agora/modules/{overmyshoulder,matching,assists,vault}/router.py` as read on 2026-12-05.
/// Workspaces and payments are view-only on mobile (purchases happen on the web by design), so no payment calls live here.
library;

import '../api/json_http.dart';
import 'cold_read_api.dart';
import 'data_finder_api.dart';
import 'front_desk_api.dart';
import 'missing_piece_api.dart';
import 'paper_rooms_api.dart';
import 'second_opinion_api.dart';
import '../vault/vault_api.dart';

// ---------------------------------------------------------------- models

/// Over My Shoulder help request (`overmyshoulder/views.py detail_view`).
class HelpRequest {
  const HelpRequest({required this.id, this.state = '', this.instrument = '', this.problem = '',
    this.urgency = 'normal', this.youAreHelper = false, this.pingStatus, this.notices = const [],
    this.role = '', this.requesterId, this.helperId, this.requesterName, this.helperName, this.rated = false,
    this.cameraAck = false, this.recordingConsent = false});

  factory HelpRequest.fromJson(Json j) => HelpRequest(
    id: str(j['id']), state: str(j['state']), instrument: str(j['instrument']),
    problem: str(j['problem']), urgency: str(j['urgency'], 'normal'),
    youAreHelper: boolean(j['you_are_helper']), pingStatus: strOrNull(j['ping_status']),
    notices: j['notices'] is List ? strList(j['notices'])
      : [for (final v in obj(j['notices']).values) '$v'],
    role: str(j['role']), requesterId: strOrNull(j['requester_id']), helperId: strOrNull(j['helper_id']),
    requesterName: strOrNull(j['requester_name']), helperName: strOrNull(j['helper_name']),
    rated: boolean(j['rated']), cameraAck: boolean(j['my_camera_ack']),
    recordingConsent: boolean(j['my_recording_consent']));

  final String id;
  final String state;
  final String instrument;
  final String problem;
  final String urgency;
  final bool youAreHelper;
  final String? pingStatus;
  final List<String> notices;

  /// `requester`, `helper` or `pinged`.
  final String role;
  final String? requesterId;
  final String? helperId;
  final String? requesterName;
  final String? helperName;
  final bool rated;
  final bool cameraAck;
  final bool recordingConsent;
}

/// My helper profile (`overmyshoulder/views.py helper_view`).
class HelperProfile {
  const HelperProfile({this.skills = '', this.languages = const ['en'], this.timezone = 'UTC',
    this.windows = const [], this.active = true, this.onCall = false, this.onCallUntil, this.sessions = 0});

  factory HelperProfile.fromJson(Json j) => HelperProfile(
    skills: str(j['skills_text']).isNotEmpty ? str(j['skills_text'])
      : strList(j['instruments']).map((t) => t.replaceAll('-', ' ')).join(', '),
    languages: strList(j['languages']), timezone: str(j['timezone'], 'UTC'),
    windows: j['windows'] is List ? [for (final w in j['windows'] as List) HelpHours.fromJson(obj(w))] : const [],
    active: boolean(j['active']), onCall: boolean(j['on_call']), onCallUntil: strOrNull(j['on_call_until']),
    sessions: j['sessions'] is int ? j['sessions'] as int : 0);

  final String skills;
  final List<String> languages;
  final String timezone;
  final List<HelpHours> windows;
  final bool active;
  final bool onCall;
  final String? onCallUntil;
  final int sessions;
}

/// Usual hours when a helper may be asked; days 0 is Monday, times "HH:MM" in the helper's time zone.
class HelpHours {
  const HelpHours({required this.days, required this.start, required this.end});

  factory HelpHours.fromJson(Json j) => HelpHours(
    days: j['days'] is List ? [for (final d in j['days'] as List) if (d is int) d] : const [],
    start: str(j['start']), end: str(j['end']));

  final List<int> days;
  final String start;
  final String end;

  Json toJson() => {'days': days, 'start': start, 'end': end};
}

/// `GET /overmyshoulder/requests/{id}/session` (jitsi.py room_for).
class VideoSession {
  const VideoSession({required this.url, this.room = '', this.cameraHint = 'rear',
    this.recordingAllowed = false});

  factory VideoSession.fromJson(Json j) => VideoSession(url: str(j['url']), room: str(j['room']),
    cameraHint: str(j['camera_hint'], 'rear'), recordingAllowed: boolean(j['recording_allowed']));

  final String url;
  final String room;
  final String cameraHint;
  final bool recordingAllowed;
}

/// `GET /matching/collision/current`.
class Collision {
  const Collision({required this.optedIn, this.userId, this.displayName, this.bridge, this.week});

  factory Collision.fromJson(Json j) {
    final c = j['collision'] is Map ? obj(j['collision']) : null;
    final bridge = c?['bridge'];
    return Collision(optedIn: boolean(j['opted_in']), userId: strOrNull(c?['user_id']),
      displayName: strOrNull(c?['display_name']), week: strOrNull(c?['week']),
      bridge: bridge == null ? null : bridge is String ? bridge
        : bridge is Map ? str(bridge['text'] ?? bridge['summary'] ?? bridge.values.join(' · '))
        : '$bridge');
  }

  final bool optedIn;
  final String? userId;
  final String? displayName;
  final String? bridge;
  final String? week;
}

/// `GET /assists/user/{id}` summary.
class AssistSummary {
  const AssistSummary({this.count = 0, this.byKind = const {}});

  factory AssistSummary.fromJson(Json j) => AssistSummary(count: integer(j['count']),
    byKind: {for (final e in obj(j['by_kind']).entries) e.key: integer(e.value)});

  final int count;
  final Map<String, int> byKind;
}

// ---------------------------------------------------------------- client

class FeaturesClient {
  FeaturesClient(this.http);

  final JsonHttp http;
  static const _v = '/v1';

  late final missingPiece = MissingPieceApi(http);
  late final secondOpinion = SecondOpinionApi(http);
  late final frontDesk = FrontDeskApi(http);
  late final coldRead = ColdReadApi(http);
  late final paperRooms = PaperRoomsApi(http);
  late final dataFinder = DataFinderApi(http);

  // Which features are on (GET /v1/features) lives in launch_features.dart (LaunchFeatures), the one client.

  // Over My Shoulder
  Future<HelpRequest> requestHelp({required String instrument, required String problem,
      String urgency = 'normal'}) async =>
    HelpRequest.fromJson(obj(await http.post('$_v/overmyshoulder/requests',
      body: {'instrument': instrument, 'problem': problem, 'urgency': urgency})));

  Future<List<HelpRequest>> myHelpRequests() async =>
    [for (final r in objList(await http.get('$_v/overmyshoulder/requests/mine'))) HelpRequest.fromJson(r)];

  Future<List<HelpRequest>> helpPings() async =>
    [for (final r in objList(await http.get('$_v/overmyshoulder/pings'))) HelpRequest.fromJson(r)];

  /// 0 turns on-call off; the server caps it (4 h).
  Future<void> setOnCall(int minutes) =>
    http.post('$_v/overmyshoulder/helper/on-call', body: {'minutes': minutes});

  /// The helper has read the on-camera notice; the call link is fetched separately with [helpSession].
  Future<void> acceptHelp(String id) =>
    http.post('$_v/overmyshoulder/requests/$id/accept', body: {'camera_notice': true});

  Future<VideoSession> helpSession(String id) async =>
    VideoSession.fromJson(obj(await http.get('$_v/overmyshoulder/requests/$id/session')));

  Future<List<HelpRequest>> helpedRequests() async =>
    [for (final r in objList(await http.get('$_v/overmyshoulder/helped'))) HelpRequest.fromJson(r)];
  /// null when the member is not a helper.
  Future<HelperProfile?> helperProfile() async {
    try {
      return HelperProfile.fromJson(obj(await http.get('$_v/overmyshoulder/helper')));
    } on AgoraApiException catch (e) {
      if (e.statusCode == 404) return null;
      rethrow;
    }
  }
  Future<void> saveHelper(HelperProfile p) => http.put('$_v/overmyshoulder/helper', body: {
    'skills_text': p.skills, 'languages': p.languages, 'timezone': p.timezone,
    'windows': [for (final w in p.windows) w.toJson()], 'active': p.active});
  Future<void> removeHelper() => http.delete('$_v/overmyshoulder/helper');
  /// `decline`, `leave`, `camera-notice`, `complete`, `no-show` or `cancel`.
  Future<void> helpAction(String id, String action) => http.post('$_v/overmyshoulder/requests/$id/$action');
  Future<void> helpRecording(String id, bool consent) =>
    http.post('$_v/overmyshoulder/requests/$id/recording-consent', body: {'consent': consent});
  /// Returns the thank-you outcome: `sent`, `unavailable`, `failed` or null.
  Future<String?> rateHelp(String id, {required int stars, bool thank = false}) async =>
    strOrNull(obj(await http.post('$_v/overmyshoulder/requests/$id/rate',
      body: {'stars': stars, 'give_assist': thank}))['thanks']);
  Future<void> reportHelp(String id, String reason, String details) =>
    http.post('$_v/overmyshoulder/requests/$id/report', body: {'reason': reason, 'details': details});
  // Collision of the Week
  Future<Collision> collision() async =>
    Collision.fromJson(obj(await http.get('$_v/matching/collision/current')));

  Future<void> setCollisionOptIn(bool on) =>
    http.post('$_v/matching/collision/${on ? 'opt-in' : 'opt-out'}');

  // Assists
  Future<AssistSummary> assistsFor(String userId) async =>
    AssistSummary.fromJson(obj(await http.get('$_v/assists/user/${Uri.encodeComponent(userId)}')));

  // Idea Vault (ciphertext only; see vault/vault_api.dart)
  late final VaultClient vault = VaultClient(http);
}
