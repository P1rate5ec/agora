import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';

import '../api/avatars.dart';
import '../api/json_http.dart';
import '../photos/photos.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'privacy.dart' show visibilityWords;

/// Why a change to the avatar failed; a refused picture says which kind it was.
String photoProblemText(Object e) => e is PhotoProblem ? e.message
  : e is AgoraApiException && e.statusCode == 503
    ? 'Agora is busy with other pictures. Try again in a minute.' : friendlyError(e);

/// What a level means for a picture: "Followers" counts as connections only, never wider (avatars/README.md).
const _means = {
  'public': 'Everyone signed in to Agora.',
  'followers': 'Your connections. For pictures, followers who are not connections still see your built avatar.',
  'matches': 'Only your connections.',
  'private': 'Only you.',
};

/// The member's own picture: upload, show, delete, and who may see it.
class AvatarPhotoSection extends StatefulWidget {
  const AvatarPhotoSection({super.key, required this.mine, required this.busy, required this.run});

  final MyAvatar mine;
  final bool busy;
  final Future<void> Function(Future<MyAvatar> Function() call, String done) run;

  @override
  State<AvatarPhotoSection> createState() => _AvatarPhotoSectionState();
}

class _AvatarPhotoSectionState extends State<AvatarPhotoSection> {
  Uint8List? _picture;
  bool _adding = false;
  String? _problem, _note;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_picture == null) _load();
  }

  @override
  void didUpdateWidget(AvatarPhotoSection old) {
    super.didUpdateWidget(old);
    if (old.mine.photoUrl == widget.mine.photoUrl) return;
    _picture = null;
    _load();
  }

  Future<void> _load() async {
    final url = widget.mine.photoUrl;
    if (url == null) return;
    try {
      final bytes = await AgoraScope.of(context).agora.avatars.photo(url);
      if (mounted && url == widget.mine.photoUrl) setState(() => _picture = bytes);
    } catch (_) {
      // The placeholder stays; the picture itself is safe on the server.
    }
  }

  Future<void> _upload() async {
    final api = AgoraScope.of(context).agora.avatars;
    setState(() { _adding = true; _problem = null; _note = null; });
    try {
      final picked = (await pickPhotos(1)).firstOrNull;
      if (picked == null) return;
      // The server takes at most 16 megapixels and keeps 512 x 512 (avatars/service.py).
      final (:photo, :note) = await readyPhoto(picked, maxPixels: 16000000, maxSide: 1024);
      if (!mounted) return;
      setState(() => _note = note);
      await widget.run(() => api.uploadPhoto(photo.bytes, fileName: photo.name),
        'Picture uploaded. It now shows next to your name.');
    } on PhotoProblem catch (e) {
      if (mounted) setState(() => _problem = e.message);
    } catch (_) {
      if (mounted) setState(() => _problem = "Couldn't open your photos. Check that Agora may use them, then try again.");
    } finally {
      if (mounted) setState(() => _adding = false);
    }
  }

  Future<void> _delete() async {
    final api = AgoraScope.of(context).agora.avatars;
    MyAvatar? left;
    final gone = await confirmAndRun(context, title: 'Delete your picture?', body: 'Your built avatar shows instead.',
      action: 'Delete', danger: true, run: () async => left = await api.deletePhoto());
    if (!gone || !mounted) return;
    setState(() => _note = null);
    await widget.run(() async => left!, 'Picture deleted. Your avatar shows instead.');
  }

  @override
  Widget build(BuildContext context) {
    final m = widget.mine;
    final api = AgoraScope.of(context).agora.avatars;
    final colors = Theme.of(context).colorScheme;
    final busy = widget.busy || _adding;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const SectionTitle('Your own picture'),
      const HelpText('A JPEG, PNG, WebP or GIF. Agora crops it to a square and removes everything hidden in the file '
        '(location, camera details and other metadata) before saving it.'),
      if (m.removedReason case final why?) Padding(padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
        child: ProblemText('A moderator removed your picture: $why')),
      Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: Wrap(spacing: 16, runSpacing: 8,
        crossAxisAlignment: WrapCrossAlignment.center, children: [
          if (m.hasPhoto) ClipOval(child: SizedBox.square(dimension: 88, child: _picture == null
            ? ColoredBox(color: colors.surfaceContainerHighest)
            : Image.memory(_picture!, fit: BoxFit.cover, semanticLabel: 'Your uploaded picture',
                errorBuilder: (_, _, _) => ColoredBox(color: colors.surfaceContainerHighest)))),
          FilledButton.icon(key: const Key('photo-upload'), onPressed: busy ? null : _upload,
            icon: const Icon(Icons.photo_library_outlined),
            label: Text(_adding ? 'Uploading…' : m.hasPhoto ? 'Replace picture' : 'Upload a picture')),
          if (m.hasPhoto && !m.showsPhoto) OutlinedButton(key: const Key('photo-use'), onPressed: busy ? null
            : () => widget.run(api.usePhoto, 'Your picture now shows next to your name.'),
            child: const Text('Use my picture')),
          if (m.hasPhoto) TextButton(key: const Key('photo-delete'), onPressed: busy ? null : _delete,
            child: const Text('Delete picture')),
        ])),
      if (_problem case final p?) Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 0), child: ProblemText(p)),
      if (_note case final n? when _problem == null) Semantics(liveRegion: true, child: HelpText(n)),
      HelpText(m.showsPhoto ? 'Showing: your picture.' : 'Showing: your built avatar.'),
      PhotoAudienceRow(userId: m.userId),
    ]);
  }
}

/// Who may see the picture. The choice shows at once and goes back when the server refuses it.
class PhotoAudienceRow extends StatefulWidget {
  const PhotoAudienceRow({super.key, required this.userId});

  final String userId;

  @override
  State<PhotoAudienceRow> createState() => _PhotoAudienceRowState();
}

class _PhotoAudienceRowState extends State<PhotoAudienceRow> {
  PhotoAudience? _now;
  Object? _error;
  bool _busy = false, _asked = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_asked) _load();
  }

  Future<void> _load() async {
    _asked = true;
    try {
      final a = await AgoraScope.of(context).agora.avatars.audience();
      if (mounted) setState(() { _now = a; _error = null; });
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _set(String level) async {
    final services = AgoraScope.of(context);
    final was = _now!;
    setState(() { _busy = true; _now = PhotoAudience(level: level, levels: was.levels); });
    try {
      final a = await services.agora.avatars.setAudience(level);
      services.avatars.forget(widget.userId);
      if (!mounted) return;
      setState(() => _now = a);
      showAgoraSnack(context, 'Saved. Your picture follows the new setting.');
    } catch (e) {
      if (!mounted) return;
      setState(() => _now = was);
      showAgoraError(context, e, doing: 'change who sees your picture');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_error case final e?) return PartProblem(text: "Couldn't load who sees your picture", error: e, onRetry: _load);
    final now = _now;
    if (now == null) return const ListTile(title: Text('Who sees your picture'), subtitle: Text('Loading…'));
    final levels = [for (final l in now.levels) if (visibilityWords.containsKey(l)) l];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      ActionRow(title: const Text('Who sees your picture'), subtitle: Text(_means[now.level] ?? ''),
        actions: [Semantics(label: 'Who sees your picture', child: DropdownButton<String>(
          key: const Key('photo-audience'), isExpanded: MediaQuery.textScalerOf(context).scale(10) > 13,
          value: levels.contains(now.level) ? now.level : null,
          items: [for (final l in levels) DropdownMenuItem(value: l, child: Text(visibilityWords[l]!))],
          onChanged: _busy ? null : (l) { if (l != null && l != now.level) _set(l); }))]),
      const HelpText('New pictures are visible to your connections only until you change this. Everyone else sees your '
        'built avatar.'),
    ]);
  }
}
