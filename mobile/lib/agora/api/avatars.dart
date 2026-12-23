/// The avatar builder and the uploaded picture (`services/agora/modules/avatars/router.py`).
library;

import 'dart:typed_data';

import 'json_http.dart';

/// Part (`hair`, `eyes`, ...) to the option chosen for it. Drawn by widgets/avatar_art.dart.
typedef AvatarSpec = Map<String, String>;

AvatarSpec _spec(Object? v) => {for (final e in obj(v).entries) e.key: str(e.value)};

class AvatarOption {
  const AvatarOption({required this.id, required this.label, this.color, this.minStep = 1, this.locked = false});

  factory AvatarOption.fromJson(Json j) => AvatarOption(id: str(j['id']), label: str(j['label']),
    color: strOrNull(j['color']), minStep: j['min_step'] == null ? 1 : integer(j['min_step']),
    locked: boolean(j['locked']));

  final String id;
  final String label;

  /// `#rrggbb` for colour parts.
  final String? color;

  /// The rank step that unlocks it.
  final int minStep;
  final bool locked;
}

class AvatarSlot {
  const AvatarSlot({required this.id, required this.label, this.options = const []});

  factory AvatarSlot.fromJson(Json j) => AvatarSlot(id: str(j['id']), label: str(j['label']),
    options: [for (final o in objList(j['options'])) AvatarOption.fromJson(o)]);

  final String id;
  final String label;
  final List<AvatarOption> options;
}

/// The member's own avatar (`GET /v1/avatars/me`).
class MyAvatar {
  const MyAvatar({required this.userId, this.showsPhoto = false, this.spec = const {}, this.photoUrl,
    this.removedReason, this.step = 1});

  factory MyAvatar.fromJson(Json j) => MyAvatar(userId: str(j['user_id']), showsPhoto: j['mode'] == 'photo',
    spec: _spec(j['spec']), photoUrl: boolean(j['has_photo']) ? strOrNull(j['photo_url']) : null,
    removedReason: strOrNull(j['photo_removed_reason']), step: j['step'] == null ? 1 : integer(j['step']));

  final String userId;

  /// Others see the uploaded picture (those who may); otherwise the built avatar.
  final bool showsPhoto;
  final AvatarSpec spec;

  /// Null when there is no uploaded picture.
  final String? photoUrl;

  /// Why a moderator removed the picture.
  final String? removedReason;

  /// Rank step 1 to 25.
  final int step;

  bool get hasPhoto => photoUrl != null;
}

/// A member's avatar as this viewer may see it.
class PublicAvatar {
  const PublicAvatar({this.spec = const {}, this.photoUrl});

  factory PublicAvatar.fromJson(Json j) => PublicAvatar(spec: _spec(j['spec']),
    photoUrl: j['mode'] == 'photo' ? strOrNull(j['photo_url']) : null);

  final AvatarSpec spec;
  final String? photoUrl;
}

/// Who sees the uploaded picture (`GET|PUT /v1/avatars/me/photo-visibility`).
class PhotoAudience {
  const PhotoAudience({required this.level, this.levels = const []});

  factory PhotoAudience.fromJson(Json j) =>
    PhotoAudience(level: str(j['photo_visibility'], 'matches'), levels: strList(j['levels']));

  final String level;
  final List<String> levels;
}

class AvatarsClient {
  const AvatarsClient(this.http);

  final JsonHttp http;
  static const _a = '/v1/avatars';

  /// The parts to build from; options above the member's rank are marked locked.
  Future<List<AvatarSlot>> catalogue() async =>
    [for (final s in objList(obj(await http.get('$_a/catalogue'))['slots'])) AvatarSlot.fromJson(s)];

  Future<MyAvatar> mine() async => _mine(await http.get('$_a/me'));

  /// Saves the built avatar and shows it.
  Future<MyAvatar> saveBuilt(AvatarSpec spec) async =>
    _mine(await http.put('$_a/me/builder', body: {'spec': spec, 'use': true}));

  Future<MyAvatar> usePhoto() async => _mine(await http.put('$_a/me/mode', body: {'mode': 'photo'}));

  /// Uploads a picture and shows it; the server crops it to a square and removes everything hidden in the file.
  Future<MyAvatar> uploadPhoto(List<int> bytes, {required String fileName}) async =>
    _mine(await http.upload('$_a/me/photo', bytes: bytes, fileName: fileName));

  Future<MyAvatar> deletePhoto() async => _mine(await http.delete('$_a/me/photo'));

  Future<PhotoAudience> audience() async => PhotoAudience.fromJson(obj(await http.get('$_a/me/photo-visibility')));

  Future<PhotoAudience> setAudience(String level) async =>
    PhotoAudience.fromJson(obj(await http.put('$_a/me/photo-visibility', body: {'photo_visibility': level})));

  /// Up to 100 members at once; null for one this viewer may not see.
  Future<Map<String, PublicAvatar?>> of(Iterable<String> userIds) async => {
    for (final e in obj(obj(await http.get('$_a/batch', query: {'ids': userIds.join(',')}))['items']).entries)
      e.key: e.value is Map ? PublicAvatar.fromJson(obj(e.value)) : null};

  /// The picture behind a `photo_url`. Only Agora's own avatar addresses are asked, with the member's token.
  Future<Uint8List> photo(String url) {
    if (!url.startsWith('$_a/')) throw ArgumentError.value(url, 'url', 'not an avatar');
    return http.bytes(url);
  }

  static MyAvatar _mine(Object? j) => MyAvatar.fromJson(obj(j));
}
