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

/// Over My Shoulder help request (`overmyshoulder/api.py request_view`).
class HelpRequest {
  const HelpRequest({required this.id, this.state = '', this.instrument = '', this.problem = '',
    this.urgency = 'normal', this.youAreHelper = false, this.pingStatus, this.notices = const []});

  factory HelpRequest.fromJson(Json j) => HelpRequest(
    id: str(j['id']), state: str(j['state']), instrument: str(j['instrument']),
    problem: str(j['problem']), urgency: str(j['urgency'], 'normal'),
    youAreHelper: boolean(j['you_are_helper']), pingStatus: strOrNull(j['ping_status']),
    notices: j['notices'] is List ? strList(j['notices'])
      : [for (final v in obj(j['notices']).values) '$v']);

  final String id;
  final String state;
  final String instrument;
  final String problem;
  final String urgency;
  final bool youAreHelper;
  final String? pingStatus;
  final List<String> notices;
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

  Future<VideoSession> acceptHelp(String id) async =>
    VideoSession.fromJson(obj(obj(await http.post('$_v/overmyshoulder/requests/$id/accept'))['session']));

  Future<void> declineHelp(String id) => http.post('$_v/overmyshoulder/requests/$id/decline');

  Future<VideoSession> helpSession(String id) async =>
    VideoSession.fromJson(obj(await http.get('$_v/overmyshoulder/requests/$id/session')));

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
