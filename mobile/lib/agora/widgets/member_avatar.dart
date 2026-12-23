import 'dart:async';
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';

import '../api/avatars.dart';
import '../api/json_http.dart';
import '../services.dart';
import 'avatar_art.dart';

/// What is known of one member's avatar. [loading] until it is; then the picture, else the built avatar, else neither
/// (initials: no visible avatar, or it could not be asked).
class AvatarLook {
  const AvatarLook({this.loading = false, this.spec, this.photo});

  final bool loading;
  final AvatarSpec? spec;
  final Uint8List? photo;
}

class _Entry {
  final look = ValueNotifier(const AvatarLook(loading: true));
  int users = 0;
  DateTime? asked;
}

/// The avatars on screen, asked for together (`GET /v1/avatars/batch`) and kept in memory only: never on the phone's
/// storage, and dropped at sign-out. Who may see which picture is the server's decision, asked again after [keepFor].
class MemberAvatars {
  MemberAvatars(this.api);

  final AvatarsClient api;
  static const keepFor = Duration(minutes: 10);
  static const _perCall = 100, _most = 400;

  final Map<String, _Entry> _entries = {};
  final Set<String> _wanted = {};
  int _session = 0;

  /// The server has no avatars at all: do not ask for every new row.
  bool _missing = false;

  ValueNotifier<AvatarLook> hold(String userId) {
    final e = _entries.putIfAbsent(userId, _Entry.new);
    e.users++;
    if (e.asked == null || DateTime.now().difference(e.asked!) > keepFor) _ask(userId, e);
    return e.look;
  }

  void release(String userId) {
    final e = _entries[userId];
    if (e != null && e.users > 0) e.users--;
    if (_entries.length > _most) _entries.removeWhere((_, e) => e.users == 0);
  }

  /// Asks again: this member's avatar was just changed.
  void forget(String userId) {
    final e = _entries[userId];
    if (e == null) return;
    if (e.users == 0) {
      _entries.remove(userId);
    } else {
      _ask(userId, e);
    }
  }

  /// At sign-out: nothing of what this member could see stays.
  void clear() {
    _session++;
    _missing = false;
    _wanted.clear();
    _entries.clear();
  }

  void _ask(String userId, _Entry e) {
    if (_missing) {
      e.look.value = const AvatarLook();
      return;
    }
    e.asked = DateTime.now();
    if (_wanted.isEmpty) scheduleMicrotask(_run);
    _wanted.add(userId);
  }

  Future<void> _run() async {
    final ids = _wanted.toList();
    _wanted.clear();
    final session = _session;
    await Future.wait([for (var i = 0; i < ids.length; i += _perCall)
      _fetch(ids.sublist(i, i + _perCall < ids.length ? i + _perCall : ids.length), session)]);
  }

  Future<void> _fetch(List<String> ids, int session) async {
    Map<String, PublicAvatar?> found;
    try {
      found = await api.of(ids);
    } catch (e) {
      if (session != _session) return;
      _missing = _missing || (e is AgoraApiException && e.statusCode == 404);
      for (final id in ids) {
        // Asked again the next time it is shown.
        _entries[id]?..asked = null..look.value = const AvatarLook();
      }
      return;
    }
    if (session != _session) return;
    await Future.wait([for (final id in ids) _show(id, found[id], session)]);
  }

  Future<void> _show(String id, PublicAvatar? a, int session) async {
    final spec = a == null || a.spec.isEmpty ? null : a.spec;
    Uint8List? photo;
    if (a?.photoUrl case final String url) {
      try {
        photo = await api.photo(url);
      } catch (_) {
        // Not theirs to see any more, or it did not arrive: the built avatar stands in.
      }
    }
    if (session == _session) _entries[id]?.look.value = AvatarLook(spec: spec, photo: photo);
  }
}

String initialsOf(String name) {
  final words = [for (final w in name.trim().split(RegExp(r'\s+'))) if (w.isNotEmpty) w];
  if (words.isEmpty) return '?';
  return [words.first, if (words.length > 1) words.last].map((w) => w.characters.first.toUpperCase()).join();
}

/// A member's avatar as this viewer may see it: their picture, else their built avatar, else initials. A plain disc
/// while it loads, never initials that a picture then replaces. Decorative: the name is always written next to it.
class MemberAvatar extends StatefulWidget {
  const MemberAvatar({super.key, required this.userId, required this.name, this.size = 40});

  /// Null for someone without an Agora account (an outside feed account): initials.
  final String? userId;
  final String name;
  final double size;

  @override
  State<MemberAvatar> createState() => _MemberAvatarState();
}

class _MemberAvatarState extends State<MemberAvatar> {
  MemberAvatars? _from;
  String? _id;
  ValueNotifier<AvatarLook>? _look;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _hold();
  }

  @override
  void didUpdateWidget(MemberAvatar old) {
    super.didUpdateWidget(old);
    if (old.userId != widget.userId) _hold();
  }

  void _hold() {
    final from = AgoraScope.of(context).avatars;
    if (identical(from, _from) && _id == widget.userId) return;
    _release();
    _from = from;
    _id = widget.userId;
    if (_id case final String id when id.isNotEmpty) _look = from.hold(id);
  }

  void _release() {
    if (_look != null) _from!.release(_id!);
    _look = null;
  }

  @override
  void dispose() {
    _release();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ExcludeSemantics(child: ClipOval(child: SizedBox.square(dimension: widget.size,
    child: _look == null ? _initials(context) : ValueListenableBuilder(valueListenable: _look!,
      builder: (context, look, _) => look.loading ? ColoredBox(color: _disc(context))
        : look.photo != null ? _photo(context, look)
        : look.spec != null ? AvatarArt(spec: look.spec!, size: widget.size) : _initials(context)))));

  Widget _photo(BuildContext context, AvatarLook look) => Image.memory(look.photo!, fit: BoxFit.cover,
    gaplessPlayback: true, cacheWidth: (widget.size * MediaQuery.devicePixelRatioOf(context)).ceil(),
    frameBuilder: (context, child, frame, now) => frame == null && !now ? ColoredBox(color: _disc(context)) : child,
    errorBuilder: (context, _, _) => look.spec == null ? _initials(context)
      : AvatarArt(spec: look.spec!, size: widget.size));

  Color _disc(BuildContext context) => Theme.of(context).colorScheme.surfaceContainerHighest;

  Widget _initials(BuildContext context) => ColoredBox(color: Theme.of(context).colorScheme.primaryContainer,
    child: Center(child: Text(initialsOf(widget.name), textScaler: TextScaler.noScaling, style: TextStyle(
      fontSize: widget.size * 0.36, color: Theme.of(context).colorScheme.onPrimaryContainer))));
}
