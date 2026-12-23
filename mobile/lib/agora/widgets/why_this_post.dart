import 'package:material_ui/material_ui.dart';

import '../api/feed_models.dart';
import '../screens/feed_settings.dart';
import '../services.dart';
import 'parts.dart';
import 'post_tile.dart' show feedError;

/// The one-line answer, from the server's code; null for one this app does not know.
String? _lead(String code, String name) => switch (code) {
  'yours' => 'Your own post.',
  'following' => 'You follow $name.',
  'repost' => 'Reposted by someone you follow.',
  'connection' => "You're connected with $name.",
  'group' => 'You share a group with $name.',
  'answers' => 'Speaks to one of your open questions.',
  'asks' => 'A question in your area that you might be able to answer.',
  'match' => '$name is a strong research match for you.',
  'topic' => 'Close to your research profile.',
  'taste' => 'Like posts you asked to see more of.',
  'recent' => 'Recent on Agora.',
  _ => null,
};

String? _reason(WhyReason r) => switch (r.code) {
  'answers' => 'Close to one of your open questions',
  'asks' => 'Asks a question in your area',
  'match' => 'You and the author match as researchers',
  'topic' => 'Close to your research profile',
  'taste' => 'Like posts you asked to see more of',
  'follow' => 'You follow the author',
  'tie' => r.tie == 'connection' ? "You're connected with the author" : 'You share a group with the author',
  'field' => 'Shared field: ${r.fields.join(', ')}',
  'fresh' => 'Posted recently',
  'discussion' => 'Active discussion',
  _ => null,
};

const _adjustments = {
  'out_of_network': "From someone you don't follow, so it ranks a little lower.",
  'seen': 'Already shown to you, so it ranks lower.',
  'less': 'Close to something you asked to see less of.',
  'author_repeat': 'Another post by the same author ranks higher, so this one ranks lower.',
  'redundancy': 'A post on the same topic ranks higher, so this one ranks lower.',
};

/// "Why this post?" on a For you post, in the web's words: the reasons (strongest first), what lowered it, and the
/// two private feedback buttons. Everything shown is the member's own data or something they can already see.
class WhyThisPost extends StatefulWidget {
  const WhyThisPost({super.key, required this.post, required this.why, required this.feedback,
    required this.onFeedback});

  final FeedStatus post;
  final FeedWhy why;
  final String? feedback;
  final ValueChanged<String?> onFeedback;

  @override
  State<WhyThisPost> createState() => _WhyThisPostState();
}

class _WhyThisPostState extends State<WhyThisPost> {
  bool _open = false;
  bool _busy = false;
  String? _problem;

  Future<void> _send(String? kind) async {
    setState(() { _busy = true; _problem = null; });
    try {
      await AgoraScope.of(context).agora.feed.feedback(widget.post.id, kind);
      if (mounted) widget.onFeedback(kind);
    } catch (e) {
      if (mounted) setState(() => _problem = 'Could not save that. ${feedError(e)}');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final quiet = theme.textTheme.bodySmall?.copyWith(color: theme.colorScheme.onSurfaceVariant);
    final lead = _lead(widget.why.lead, widget.post.label);
    final more = widget.feedback == 'more';
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Semantics(button: true, expanded: _open, child: InkWell(key: Key('why-${widget.post.id}'),
        onTap: () => setState(() => _open = !_open),
        child: ConstrainedBox(constraints: const BoxConstraints(minHeight: 44), child: Row(children: [
          Expanded(child: Text.rich(TextSpan(style: quiet, children: [
            TextSpan(text: 'Why this post?', style: quiet?.copyWith(fontWeight: FontWeight.w600)),
            if (lead != null) TextSpan(text: ' $lead'),
          ]))),
          Icon(_open ? Icons.expand_less : Icons.expand_more, size: 20, color: theme.colorScheme.onSurfaceVariant),
        ])))),
      if (_open) ...[
        for (final r in widget.why.reasons) if (_reason(r) case final String text) Padding(
          padding: const EdgeInsets.only(bottom: 4, right: 8), child: Text('$text · ${(r.share * 100).round()}% of its score',
            style: theme.textTheme.bodySmall)),
        for (final a in widget.why.adjustments) if (_adjustments[a] case final String text) Padding(
          padding: const EdgeInsets.only(bottom: 4, right: 8), child: Text(text, style: quiet)),
        Wrap(spacing: 8, children: [
          FilterChip(label: const Text('Show more like this'), selected: more,
            onSelected: _busy ? null : (_) => _send(more ? null : 'more')),
          ActionChip(label: const Text('Show less like this'), onPressed: _busy ? null : () => _send('less')),
        ]),
        Text('${more ? "You'll see more like this. " : ''}Your feedback is private: the author is never told.',
          style: quiet),
        TextButton(onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(
          builder: (_) => const FeedSettingsScreen())), child: const Text('How For you works')),
        if (_problem != null) ProblemText(_problem!),
      ],
    ]);
  }
}

/// What is left of a post after "Show less like this".
class LessNote extends StatefulWidget {
  const LessNote({super.key, required this.postId, required this.onUndo});

  final String postId;
  final VoidCallback onUndo;

  @override
  State<LessNote> createState() => _LessNoteState();
}

class _LessNoteState extends State<LessNote> {
  bool _busy = false;
  String? _problem;

  Future<void> _undo() async {
    setState(() { _busy = true; _problem = null; });
    try {
      await AgoraScope.of(context).agora.feed.feedback(widget.postId, null);
      if (mounted) widget.onUndo();
    } catch (e) {
      if (mounted) setState(() => _problem = 'Could not save that. ${feedError(e)}');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => ActionRow(
    title: Semantics(liveRegion: true, child: const Text("Hidden. You'll see less like this.")),
    subtitle: _problem == null ? null : ProblemText(_problem!),
    actions: [TextButton(onPressed: _busy ? null : _undo, child: const Text('Undo'))]);
}
