import 'package:material_ui/material_ui.dart';

import '../api/feed_models.dart';
import '../photos/photos.dart';
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/post_tile.dart';

export '../photos/photos.dart' show PickedPhoto, pickPhotos;

const _maxPhotos = 4;

/// What came of the compose screen. [post] is null when the server could not read the new post back.
class Written {
  const Written(this.post);

  final FeedStatus? post;
}

/// Write a post, or a reply to [replyTo]. Null when nothing was sent.
Future<Written?> writePost(BuildContext context, {FeedStatus? replyTo}) => Navigator.of(context).push<Written>(
  MaterialPageRoute(fullscreenDialog: true, builder: (_) => ComposePostScreen(replyTo: replyTo)));

class _Photo {
  _Photo(this.photo, this.note);

  final PickedPhoto photo;

  /// What the member should know about how it is posted.
  final String? note;
  final description = TextEditingController();

  /// Set once uploaded, with the description it was uploaded with.
  String? id;
  String? sentDescription;
  String? problem;
}

/// Text, who can see it, a content warning and up to four described photos.
class ComposePostScreen extends StatefulWidget {
  const ComposePostScreen({super.key, this.replyTo});

  final FeedStatus? replyTo;

  @override
  State<ComposePostScreen> createState() => _ComposePostScreenState();
}

class _ComposePostScreenState extends State<ComposePostScreen> {
  final _text = TextEditingController();
  final _warning = TextEditingController();
  late final int _widest = widget.replyTo == null ? 0
    : feedAudiences.indexOf(widget.replyTo!.visibility).clamp(0, feedAudiences.length - 1);
  late String _audience = feedAudiences[_widest];
  bool _warn = false;
  final List<_Photo> _photos = [];
  bool _busy = false;

  /// Photos are being chosen and made small enough.
  bool _adding = false;
  String? _problem;

  bool get _empty => _text.text.trim().isEmpty && _photos.isEmpty;
  bool get _undescribed => _photos.any((p) => p.description.text.trim().isEmpty);

  @override
  void dispose() {
    _text.dispose();
    _warning.dispose();
    for (final p in _photos) {
      p.description.dispose();
    }
    super.dispose();
  }

  Future<void> _addPhotos() async {
    setState(() { _problem = null; _adding = true; });
    try {
      final picked = await pickPhotos(_maxPhotos - _photos.length);
      for (final p in picked) {
        if (_photos.length >= _maxPhotos) {
          _problem = 'At most $_maxPhotos photos per post.';
          break;
        }
        try {
          final (:photo, :note) = await readyPhoto(p, animates: true);
          if (!mounted) return;
          setState(() => _photos.add(_Photo(photo, note)));
        } on PhotoProblem catch (e) {
          _problem = e.message;
        }
      }
    } catch (_) {
      _problem = "Couldn't open your photos. Check that Agora may use them, then try again.";
    }
    if (mounted) setState(() => _adding = false);
  }

  Future<void> _send() async {
    if (_empty || _busy || _adding) return;
    if (_undescribed) {
      setState(() => _problem = 'Every photo needs a description before you can post.');
      return;
    }
    final feed = AgoraScope.of(context).agora.feed;
    setState(() { _busy = true; _problem = null; });
    try {
      for (final p in _photos) {
        final words = p.description.text.trim();
        if (p.id != null && p.sentDescription == words) continue; // already up from an earlier try
        try {
          p.id = await feed.uploadPhoto(p.photo.bytes, fileName: p.photo.name, description: words);
          p.sentDescription = words;
          p.problem = null;
        } catch (e) {
          p.problem = feedError(e);
          if (mounted) {
            setState(() {
              _busy = false;
              _problem = 'A photo did not upload. Your post is kept: fix or remove that photo and try again.';
            });
          }
          return;
        }
      }
      final post = await feed.write(_text.text.trim(), visibility: _audience, replyTo: widget.replyTo?.id,
        warning: _warn ? _warning.text.trim() : null, mediaIds: [for (final p in _photos) p.id!]);
      if (!mounted) return;
      showAgoraSnack(context, widget.replyTo == null ? 'Posted to your feed.' : 'Reply posted.');
      Navigator.pop(context, Written(post));
    } catch (e) {
      // Text, photos and choices stay as they were: fix or try again.
      if (mounted) setState(() { _busy = false; _problem = feedError(e); });
    }
  }

  Future<void> _leave() async {
    final leave = await confirmAndRun(context, title: 'Discard this ${widget.replyTo == null ? 'post' : 'reply'}?',
      action: 'Discard', cancel: 'Keep writing', danger: true, run: () async {});
    if (leave && mounted) Navigator.pop(context);
  }

  List<Widget> _photo(int i) {
    final p = _photos[i];
    return [
      const SizedBox(height: 12),
      Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        ClipRRect(borderRadius: BorderRadius.circular(8), child: Image.memory(p.photo.bytes, width: 72, height: 72,
          cacheWidth: 216, fit: BoxFit.cover, excludeFromSemantics: true,
          errorBuilder: (_, _, _) => const SizedBox(width: 72, height: 72, child: Icon(Icons.image_outlined)))),
        const SizedBox(width: 12),
        Expanded(child: TextField(key: Key('photo-alt-$i'), controller: p.description, maxLength: 1500, minLines: 1,
          maxLines: 4, enabled: !_busy, onChanged: (_) => setState(() {}), decoration: InputDecoration(
            labelText: 'Describe photo ${i + 1}', helperText: "What it shows, for people who can't see it",
            helperMaxLines: 3, counterText: ''))),
        IconButton(tooltip: 'Remove photo ${i + 1}', icon: const Icon(Icons.close), onPressed: _busy ? null
          : () => setState(() => _photos.removeAt(i).description.dispose())),
      ]),
      if (p.note != null) HelpText(p.note!, padding: const EdgeInsets.only(top: 4)),
      if (p.problem != null) ProblemText(p.problem!),
    ];
  }

  @override
  Widget build(BuildContext context) {
    final reply = widget.replyTo;
    final quote = reply == null ? '' : reply.spoilerText.isNotEmpty ? 'Content warning: ${reply.spoilerText}' : reply.text;
    return PopScope(
      canPop: !_busy && _empty,
      onPopInvokedWithResult: (didPop, _) { if (!didPop && !_busy) _leave(); },
      child: Scaffold(
        appBar: AppBar(title: Text(reply == null ? 'New post' : 'Reply'), actions: [
          Padding(padding: const EdgeInsets.only(right: 8), child: FilledButton(key: const Key('compose-send'),
            onPressed: _busy || _adding || _empty ? null : _send,
            child: Text(_busy ? 'Posting…' : reply == null ? 'Post' : 'Reply'))),
        ]),
        body: ListView(padding: const EdgeInsets.all(16), children: [
          if (reply != null) ...[
            Text('Replying to ${reply.label}', style: Theme.of(context).textTheme.titleSmall),
            if (quote.isNotEmpty) Text(quote, maxLines: 4, overflow: TextOverflow.ellipsis,
              style: TextStyle(color: Theme.of(context).colorScheme.onSurfaceVariant)),
          ],
          if (_problem != null) ProblemText(_problem!),
          if (_warn) TextField(key: const Key('compose-warning'), controller: _warning, maxLength: 200, enabled: !_busy,
            decoration: const InputDecoration(labelText: 'Warning shown before the post',
              hintText: 'For example: unpublished results')),
          TextField(key: const Key('compose-text'), controller: _text, autofocus: true, minLines: 4, maxLines: 12,
            maxLength: 500, enabled: !_busy, onChanged: (_) => setState(() {}),
            decoration: InputDecoration(hintText: reply == null ? 'Share a paper, a question or a result'
              : 'Write a reply')),
          for (var i = 0; i < _photos.length; i++) ..._photo(i),
          const SizedBox(height: 8),
          DropdownButtonFormField<String>(key: const Key('compose-audience'), initialValue: _audience, isExpanded: true,
            decoration: const InputDecoration(labelText: 'Who can see this'),
            items: [for (final a in feedAudiences.skip(_widest)) DropdownMenuItem(value: a,
              child: Text(audienceWords[a]!.$1))],
            onChanged: _busy ? null : (a) => setState(() => _audience = a ?? _audience)),
          HelpText(audienceWords[_audience]!.$2, padding: const EdgeInsets.symmetric(vertical: 8)),
          SwitchListTile(key: const Key('compose-warn'), contentPadding: EdgeInsets.zero, value: _warn,
            title: const Text('Content warning'), subtitle: const Text('Folds the post until the reader opens it'),
            onChanged: _busy ? null : (v) => setState(() => _warn = v)),
          Align(alignment: AlignmentDirectional.centerStart, child: OutlinedButton.icon(
            key: const Key('compose-photo'), icon: const Icon(Icons.photo_outlined),
            label: Text(_adding ? 'Adding…' : _photos.isEmpty ? 'Add photos' : 'Add another photo'),
            onPressed: _busy || _adding || _photos.length >= _maxPhotos ? null : _addPhotos)),
        ])));
  }
}
