import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/feed_models.dart';
import '../api/json_http.dart';
import '../screens/compose_post.dart';
import '../screens/groups.dart';
import '../screens/post_thread.dart';
import '../screens/profile.dart';
import '../services.dart';
import 'errors.dart';
import 'linked_text.dart';
import 'loader.dart';
import 'member_avatar.dart';
import 'parts.dart';
import 'safety_menu.dart';
import 'why_this_post.dart';

/// Why a feed call failed, in plain words (a lost feed connection says where to connect it again).
String feedError(Object e) {
  final lost = e is AgoraApiException && RegExp('connect your feed', caseSensitive: false).hasMatch(e.message);
  return lost ? 'Your feed is not connected. Open Home to connect it, then try again.' : friendlyError(e);
}

void showFeedError(BuildContext context, Object e, {required String doing}) =>
  showAgoraSnack(context, "Couldn't $doing. ${feedError(e)}");

/// Audience code to its words (the same as on the web).
const audienceWords = {
  'public': ('Public', 'Anyone on Agora can see this post, and it can appear in For you.'),
  'unlisted': ('Quiet public', 'Anyone with the link can see it, but it stays out of For you and public lists.'),
  'private': ('Followers only', "Only your followers and the people you mention can see it. It can't be reposted."),
  'direct': ('Mentioned only', 'Only the people you mention with @ can see it.'),
};

/// The member's own feed token, still needed to block an account from outside Agora on the feed engine.
/// The first time it opens the browser to connect it; dev mode shares the Agora token.
Future<bool> ensureFeedToken(BuildContext context) async {
  final mt = AgoraScope.of(context).mastodonTokens;
  if (mt == null) return true;
  if (await mt.accessToken() != null || await mt.restore()) return true;
  try {
    await mt.signIn();
    return true;
  } catch (e) {
    if (context.mounted) showAgoraError(context, e, doing: 'connect your feed');
    return false;
  }
}

/// One feed post: author, time, audience, the body (folded behind its content warning), photos, and reply, like,
/// repost and save, with everything else in the More menu. Actions show at once and go back when the server refuses.
class PostTile extends StatefulWidget {
  const PostTile({super.key, required this.post, this.detail = false, this.onRemoved, this.onBlocked, this.onReplied,
    this.feedback, this.onFeedback});

  final FeedStatus post;

  /// On the post's own page: no "open the conversation", and the content warning starts open.
  final bool detail;
  final VoidCallback? onRemoved;
  final VoidCallback? onBlocked;
  final VoidCallback? onReplied;

  /// What this member told For you about the post (`less`, `more` or nothing). The list keeps it: a tile that scrolls
  /// away is thrown away. Without [onFeedback] the post does not say why it is here.
  final String? feedback;
  final ValueChanged<String?>? onFeedback;

  @override
  State<PostTile> createState() => _PostTileState();
}

class _PostTileState extends State<PostTile> {
  late bool _open = widget.detail || widget.post.spoilerText.isEmpty;
  late bool _liked, _reposted, _saved;
  late int _likes, _reposts, _replies;
  final Set<String> _busy = {};

  @override
  void initState() {
    super.initState();
    _take(widget.post);
  }

  @override
  void didUpdateWidget(PostTile old) {
    super.didUpdateWidget(old);
    if (!identical(old.post, widget.post)) _take(widget.post);
  }

  void _take(FeedStatus s) {
    _liked = s.favourited;
    _reposted = s.reblogged;
    _saved = s.bookmarked;
    _likes = s.favourites;
    _reposts = s.reblogs;
    _replies = s.replies;
  }

  Future<void> _like() async {
    if (!_busy.add('like')) return;
    final was = _liked, count = _likes;
    setState(() { _liked = !was; _likes = was ? (count > 0 ? count - 1 : 0) : count + 1; });
    try {
      final s = await AgoraScope.of(context).agora.feed.like(widget.post.id, on: !was);
      if (mounted) setState(() { _liked = s.favourited; _likes = s.favourites; });
    } catch (e) {
      if (mounted) {
        setState(() { _liked = was; _likes = count; });
        showFeedError(context, e, doing: 'update the like');
      }
    } finally {
      _busy.remove('like');
    }
  }

  Future<void> _save() async {
    if (!_busy.add('save')) return;
    final was = _saved;
    setState(() => _saved = !was);
    try {
      await AgoraScope.of(context).agora.feed.save(widget.post.id, on: !was);
      if (mounted) showAgoraSnack(context, was ? 'Removed from saved.' : 'Saved. Only you can see it.');
    } catch (e) {
      if (mounted) {
        setState(() => _saved = was);
        showFeedError(context, e, doing: 'update your saved posts');
      }
    } finally {
      _busy.remove('save');
    }
  }

  /// A repost reaches other people, so it is asked first; taking it back is not.
  Future<void> _repost() async {
    final feed = AgoraScope.of(context).agora.feed;
    final on = !_reposted;
    Future<void> run() async {
      final s = await feed.repost(widget.post.id, on: on);
      if (mounted) setState(() { _reposted = s.reblogged; _reposts = s.reblogs; });
    }
    if (on) {
      final done = await confirmAndRun(context, title: 'Repost to your followers?',
        body: 'Your followers will see this post in their feed, with your name on it. You can undo it any time.',
        action: 'Repost', run: run, problem: feedError);
      if (done && mounted) showAgoraSnack(context, 'Reposted to your followers.');
      return;
    }
    if (!_busy.add('repost')) return;
    try {
      await run();
      if (mounted) showAgoraSnack(context, 'Repost removed.');
    } catch (e) {
      if (mounted) showFeedError(context, e, doing: 'update the repost');
    } finally {
      _busy.remove('repost');
    }
  }

  Future<void> _reply() async {
    final sent = await writePost(context, replyTo: widget.post);
    if (sent == null || !mounted) return;
    setState(() => _replies++);
    widget.onReplied?.call();
  }

  void _thread() => Navigator.of(context).push(MaterialPageRoute<void>(
    builder: (_) => PostThreadScreen(postId: widget.post.id)));

  void _group(String id) => Navigator.of(context).push(MaterialPageRoute<void>(
    builder: (_) => GroupDetailScreen(groupId: id)));

  Future<void> _menu(String action) async {
    final s = widget.post;
    final services = AgoraScope.of(context);
    switch (action) {
      case 'thread':
        _thread();
      case 'discuss':
        if (s.discussGroupId case final String id) return _group(id);
        try {
          final id = await services.agora.feed.discuss(s.id);
          if (mounted && id != null) _group(id);
        } catch (e) {
          if (mounted) showFeedError(context, e, doing: 'open the discussion');
        }
      case 'report':
        await reportContent(context, kind: 'feed_status', targetId: s.id, targetUserId: s.authorUserId);
      case 'block':
        var blocked = false;
        await confirmBlock(context, s.label, () async {
          // An Agora member is blocked through Agora (which mirrors it to chat and feed); an outside feed account
          // only on the feed engine.
          final uid = s.authorUserId;
          if (uid != null) {
            await services.agora.block(uid);
          } else {
            if (!await ensureFeedToken(context)) throw const FormatException('feed not connected');
            await services.mastodon.block(s.accountId);
          }
          blocked = true;
        });
        if (blocked && mounted) widget.onBlocked?.call();
      case 'delete':
        final done = await confirmAndRun(context, title: 'Delete this post for everyone?',
          body: "This can't be undone.", action: 'Delete', danger: true, problem: feedError,
          run: () => services.agora.feed.delete(s.id));
        if (!done || !mounted) return;
        showAgoraSnack(context, 'Post deleted.');
        widget.onRemoved?.call();
    }
  }

  Widget _action(IconData icon, String tip, int? count, VoidCallback? onTap, {bool on = false}) => Row(
    mainAxisSize: MainAxisSize.min, children: [
      IconButton(tooltip: tip, onPressed: onTap, isSelected: on, iconSize: 20,
        color: on ? Theme.of(context).colorScheme.primary : null, icon: Icon(icon)),
      if (count != null && count > 0) Text('$count'),
    ]);

  @override
  Widget build(BuildContext context) {
    final s = widget.post;
    final onFeedback = widget.onFeedback;
    if (widget.feedback == 'less' && onFeedback != null) return LessNote(postId: s.id, onUndo: () => onFeedback(null));
    final theme = Theme.of(context);
    final muted = theme.textTheme.bodySmall?.copyWith(color: theme.colorScheme.onSurfaceVariant);
    final author = s.authorUserId;
    return InkWell(
      onTap: widget.detail ? null : _thread,
      child: Padding(padding: const EdgeInsets.fromLTRB(16, 12, 8, 4),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (s.reposted) Text('Reposted by ${s.repostedBy ?? 'someone'}', style: muted),
          if (s.inReplyToId != null && !widget.detail) Text('A reply', style: muted),
          Row(children: [
            MemberAvatar(userId: author, name: s.label, size: 36),
            const SizedBox(width: 10),
            Expanded(child: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
              SmallTap(
                onTap: author == null || s.mine ? null : () => Navigator.of(context).push(MaterialPageRoute<void>(
                  builder: (_) => ProfileScreen(userId: author))),
                child: Text(s.label, style: theme.textTheme.titleSmall)),
              if (s.createdAt != null) Text(agoWords(s.createdAt), style: muted),
              if (s.visibility != 'public' && audienceWords[s.visibility] != null)
                Text(audienceWords[s.visibility]!.$1, style: muted),
            ])),
          ]),
          const SizedBox(height: 4),
          if (s.spoilerText.isNotEmpty) ...[
            Text('Content warning: ${s.spoilerText}'),
            TextButton(onPressed: () => setState(() => _open = !_open),
              child: Text(_open ? 'Hide post' : 'Show post')),
          ],
          if (_open) ...[
            if (s.text.isNotEmpty) widget.detail ? ReadText(s.text) : LinkedText(s.text),
            if (s.media.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8, right: 8),
              child: PostMedia(media: s.media)),
          ],
          Wrap(crossAxisAlignment: WrapCrossAlignment.center, spacing: 4, children: [
            _action(Icons.reply, 'Reply', _replies, _reply),
            _action(_liked ? Icons.star : Icons.star_border, _liked ? 'Unlike' : 'Like', _likes, _like, on: _liked),
            _action(Icons.repeat, _reposted ? 'Undo repost'
              : s.canRepost ? 'Repost' : "This post can't be reposted", _reposts,
              s.canRepost || _reposted ? _repost : null, on: _reposted),
            _action(_saved ? Icons.bookmark : Icons.bookmark_border, _saved ? 'Remove from saved' : 'Save', null, _save,
              on: _saved),
            PopupMenuButton<String>(tooltip: 'More', onSelected: _menu, itemBuilder: (_) => [
              if (!widget.detail) const PopupMenuItem(value: 'thread', child: Text('Open the conversation')),
              PopupMenuItem(value: 'discuss', child: Text(s.discussGroupId == null ? 'Discuss in a group'
                : 'Open the discussion group')),
              if (!s.mine) const PopupMenuItem(value: 'report', child: Text('Report')),
              if (!s.mine) PopupMenuItem(value: 'block', child: Text('Block ${s.label}')),
              if (s.mine) const PopupMenuItem(value: 'delete', child: Text('Delete post')),
            ]),
          ]),
          if (s.why case final why? when onFeedback != null && !s.mine && !widget.detail)
            WhyThisPost(post: s, why: why, feedback: widget.feedback, onFeedback: onFeedback),
        ])));
  }
}

/// Photos with their descriptions; a tap opens one whole. Videos and sound open outside the app.
class PostMedia extends StatelessWidget {
  const PostMedia({super.key, required this.media});

  final List<FeedMedia> media;

  @override
  Widget build(BuildContext context) => Wrap(spacing: 8, runSpacing: 8, children: [
    for (final m in media.take(4))
      if (m.isPhoto) Semantics(
        label: m.description.isEmpty ? 'Photo without a description' : 'Photo: ${m.description}',
        button: true, excludeSemantics: true, onTap: () => _show(context, m),
        child: InkWell(onTap: () => _show(context, m), child: ClipRRect(borderRadius: BorderRadius.circular(8),
          child: Image.network(m.previewUrl.isEmpty ? m.url : m.previewUrl, fit: BoxFit.cover,
            width: media.length == 1 ? 280 : 136, height: media.length == 1 ? 200 : 136,
            errorBuilder: (_, _, _) => _broken(context, media.length == 1 ? 280 : 136)))))
      else OutlinedButton.icon(icon: const Icon(Icons.play_arrow), onPressed: () async {
          final ok = await launchUrl(Uri.parse(m.url), mode: LaunchMode.externalApplication);
          if (!ok && context.mounted) showAgoraSnack(context, 'Could not open it.');
        },
        label: Text('${m.type == 'audio' ? 'Play sound' : 'Play video'}'
          '${m.description.isEmpty ? '' : ': ${m.description}'}')),
  ]);

  static Widget _broken(BuildContext context, double width) => Container(width: width, height: 136,
    color: Theme.of(context).colorScheme.surfaceContainerHighest, alignment: Alignment.center,
    child: const Icon(Icons.broken_image_outlined));

  void _show(BuildContext context, FeedMedia m) => Navigator.of(context).push(MaterialPageRoute<void>(
    fullscreenDialog: true,
    builder: (context) => Scaffold(
      appBar: AppBar(title: const Text('Photo')),
      body: Column(children: [
        Expanded(child: InteractiveViewer(child: Center(child: Image.network(m.url, fit: BoxFit.contain,
          semanticLabel: m.description.isEmpty ? 'Photo without a description' : m.description,
          errorBuilder: (_, _, _) => const Text("Couldn't load this photo."))))),
        if (m.description.isNotEmpty) ConstrainedBox(constraints: const BoxConstraints(maxHeight: 200),
          child: SingleChildScrollView(padding: const EdgeInsets.all(16), child: Text(m.description))),
      ]))));
}
