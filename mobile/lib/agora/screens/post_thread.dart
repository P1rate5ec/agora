import 'package:material_ui/material_ui.dart';

import '../api/feed_models.dart';
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/post_tile.dart';
import 'compose_post.dart';

/// Replies in reading order (each reply directly after what it answers) with how deep each one sits.
List<(FeedStatus, int)> threadOrder(String root, List<FeedStatus> all) {
  final known = {for (final s in all) s.id};
  final under = <String, List<FeedStatus>>{};
  for (final s in all) {
    final parent = s.inReplyToId;
    // At the top level also a reply whose parent this member may not see, so nothing is lost.
    final at = parent == null || !known.contains(parent) ? root : parent;
    (under[at] ??= []).add(s);
  }
  final out = <(FeedStatus, int)>[];
  final placed = <String>{};
  // A list of what is still to place, not recursion: other people decide how deep a thread goes.
  final next = [for (final s in (under[root] ?? const <FeedStatus>[]).reversed) (s, 0)];
  while (next.isNotEmpty) {
    final (s, depth) = next.removeLast();
    if (!placed.add(s.id)) continue;
    out.add((s, depth));
    next.addAll([for (final r in (under[s.id] ?? const <FeedStatus>[]).reversed) (r, depth + 1)]);
  }
  return out;
}

/// One post with the conversation around it: what it answers above, the replies below, and a reply bar.
class PostThreadScreen extends StatefulWidget {
  const PostThreadScreen({super.key, required this.postId});

  final String postId;

  @override
  State<PostThreadScreen> createState() => _PostThreadScreenState();
}

class _PostThreadScreenState extends State<PostThreadScreen> {
  @override
  Widget build(BuildContext context) {
    final feed = AgoraScope.of(context).agora.feed;
    return Scaffold(
      appBar: AppBar(title: const Text('Post')),
      body: AgoraLoader<FeedThread>(
        load: () => feed.thread(widget.postId),
        builder: (context, t, reload) {
          final replies = threadOrder(t.status.id, t.descendants);
          // The feed counts every reply; the list leaves out people blocked or muted and replies not shared here.
          final hidden = t.status.replies - replies.length;
          return Column(children: [
            Expanded(child: ListView(physics: const AlwaysScrollableScrollPhysics(), children: [
              if (t.ancestors.isNotEmpty) const SectionTitle('Earlier in the conversation'),
              for (final s in t.ancestors) ...[
                PostTile(key: ValueKey(s.id), post: s, onRemoved: reload, onBlocked: reload, onReplied: reload),
                const Divider(height: 1),
              ],
              PostTile(key: ValueKey(t.status.id), post: t.status, detail: true, onReplied: reload,
                onRemoved: () => Navigator.of(context).maybePop(), onBlocked: () => Navigator.of(context).maybePop()),
              const Divider(height: 1),
              const SectionTitle('Replies'),
              if (replies.isEmpty) HelpText(hidden > 0
                ? "Replies aren't shown to you. They come from people you blocked or muted, or they weren't shared with you."
                : 'No replies yet. Start the conversation.'),
              for (final (s, depth) in replies) Container(
                margin: EdgeInsetsDirectional.only(start: 12.0 * (depth > 3 ? 3 : depth)),
                decoration: depth == 0 ? null : BoxDecoration(border: BorderDirectional(
                  start: BorderSide(color: Theme.of(context).dividerColor, width: 2))),
                child: PostTile(key: ValueKey(s.id), post: s, onRemoved: reload, onBlocked: reload, onReplied: reload)),
              if (replies.isNotEmpty && hidden > 0) HelpText(
                'Not shown here ($hidden): replies from people you blocked or muted, or not shared with you.'),
              const SizedBox(height: 24),
            ])),
            SafeArea(top: false, child: Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: SizedBox(
              width: double.infinity, child: OutlinedButton(key: const Key('thread-reply'),
                onPressed: () async {
                  if (await writePost(context, replyTo: t.status) != null) await reload();
                },
                child: const Text('Write a reply'))))),
          ]);
        }));
  }
}
