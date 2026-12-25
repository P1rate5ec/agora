import 'package:material_ui/material_ui.dart';

import '../api/questions.dart';
import '../services.dart';
import '../widgets/parts.dart';
import 'questions_community.dart';
import 'questions_widgets.dart';
import '../theme.dart';

/// One answer or reply with its replies, Reddit style: tap the header or the
/// thread line beside the replies to collapse the whole subtree.
class PostTile extends StatefulWidget {
  const PostTile({super.key, required this.questionId, required this.post,
    required this.onChanged, required this.onReload, this.community, this.standing});

  final String questionId;
  final QuestionPost post;

  /// The viewer's `reply_anonymous` on this thread.
  final String? standing;

  /// The question's community slug; admins of it get the admin menu (`can.moderate`).
  final String? community;

  /// A call returned the whole page again (reply, edit, accept).
  final ValueChanged<QuestionFull> onChanged;

  /// Something changed that only a fresh load shows (delete).
  final Future<void> Function() onReload;

  @override
  State<PostTile> createState() => _PostTileState();
}

class _PostTileState extends State<PostTile> {
  bool _collapsed = false;
  bool _replying = false;
  /// What the person set the switch to; null until they touch it, so it follows [PostTile.standing].
  bool? _anonymous;
  bool _sending = false;
  final _reply = TextEditingController();

  @override
  void dispose() {
    _reply.dispose();
    super.dispose();
  }

  QuestionsClient get _api => AgoraScope.of(context).agora.questions;
  QuestionPost get _p => widget.post;

  void _toggle() => setState(() => _collapsed = !_collapsed);

  Future<void> _sendReply() async {
    final text = _reply.text.trim();
    if (text.isEmpty || _sending) return;
    setState(() => _sending = true);
    try {
      final full = await _api.write(widget.questionId, text, parentId: _p.id,
        anonymous: _anonymous ?? (widget.standing != null ? true : null));
      if (!mounted) return;
      _reply.clear();
      setState(() { _replying = false; _anonymous = null; });
      widget.onChanged(full);
    } catch (e) {
      if (mounted) await showQuestionsError(context, e);
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _menu(String action) async {
    switch (action) {
      case 'edit':
        final text = await editTextDialog(context, title: 'Edit', initial: _p.body,
          maxLength: _p.kind == 'answer' ? 10000 : 2000);
        if (text == null || !mounted) return;
        try {
          widget.onChanged(await _api.editPost(_p.id, text));
        } catch (e) {
          if (mounted) await showQuestionsError(context, e);
        }
      case 'delete':
        if (!await confirmQuestionsDialog(context, 'Delete this post?',
            'It cannot be brought back. Replies under it stay.')) {
          return;
        }
        try {
          await _api.deletePost(_p.id);
          await widget.onReload();
        } catch (e) {
          if (mounted) await showQuestionsError(context, e);
        }
      case 'report':
        await reportQuestionContent(context,
          (reason, details) => _api.reportPost(_p.id, reason: reason, details: details));
    }
  }

  Future<void> _accept() async {
    try {
      widget.onChanged(await _api.accept(widget.questionId, _p.accepted ? null : _p.id));
    } catch (e) {
      if (mounted) await showQuestionsError(context, e);
    }
  }

  Widget _header(BuildContext context) {
    final theme = Theme.of(context);
    final muted = TextStyle(color: theme.colorScheme.onSurfaceVariant, fontSize: AgoraBrand.readingSize);
    return Semantics(button: true, expanded: !_collapsed, child: InkWell(
      key: Key('post-header-${_p.id}'),
      onTap: _toggle,
      child: Container(constraints: const BoxConstraints(minHeight: 48), alignment: AlignmentDirectional.centerStart,
        padding: const EdgeInsets.symmetric(vertical: 4), child: Wrap(
        spacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
          if (_collapsed) Text('[+]', style: muted),
          ...authorLabel(_p.author, style: const TextStyle(fontWeight: FontWeight.w600, fontSize: AgoraBrand.readingSize)),
          Text(agoShort(_p.createdAt) + (_p.editedAt != null ? ' (edited)' : ''), style: muted),
          if (_p.accepted) const SolvedBadge(label: 'Accepted answer'),
          if (_collapsed) Text('${_p.score} points · ${_p.threadSize - 1} replies hidden', style: muted),
        ]))));
  }

  Widget _body(BuildContext context) {
    final muted = TextStyle(color: Theme.of(context).colorScheme.onSurfaceVariant,
      fontStyle: FontStyle.italic);
    if (_p.status == 'deleted') return Text('[deleted]', style: muted);
    if (_p.status == 'removed') {
      final why = _p.removedReason;
      return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(why == null ? '[removed by moderators]' : '[removed by moderators: $why]', style: muted),
        if (_p.body.isNotEmpty) ReadText(_p.body),
      ]);
    }
    // Plain text only: line breaks kept, nothing interpreted as markup.
    return ReadText(_p.body);
  }

  Widget _actions(BuildContext context) {
    final can = _p.can;
    return Wrap(crossAxisAlignment: WrapCrossAlignment.center, children: [
      VoteControl(targetId: _p.id, score: _p.score, myVote: _p.myVote, enabled: can.vote,
        vertical: false, onVote: (v) => _api.votePost(_p.id, v)),
      if (can.reply) TextButton(key: Key('reply-${_p.id}'),
        onPressed: () => setState(() => _replying = !_replying), child: const Text('Reply')),
      if (can.accept) TextButton(key: Key('accept-${_p.id}'), onPressed: _accept,
        child: Text(_p.accepted ? 'Unaccept' : 'Accept')),
      if (can.edit || can.delete || !_p.mine && !_p.gone) PopupMenuButton<String>(
        key: Key('post-menu-${_p.id}'),
        tooltip: 'More', icon: const Icon(Icons.more_horiz, size: 18),
        onSelected: _menu,
        itemBuilder: (_) => [
          if (can.edit) const PopupMenuItem(value: 'edit', child: Text('Edit')),
          if (can.delete) const PopupMenuItem(value: 'delete', child: Text('Delete')),
          if (!_p.mine && !_p.gone) const PopupMenuItem(value: 'report', child: Text('Report')),
        ]),
      if (can.moderate && widget.community != null) CommunityAdminMenu(slug: widget.community!,
        kind: 'post', targetId: _p.id, removed: _p.status == 'removed', onDone: widget.onReload),
    ]);
  }

  Widget _replyBox() => Padding(padding: const EdgeInsets.only(bottom: 8), child: Column(
    crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      TextField(key: Key('reply-field-${_p.id}'), controller: _reply, maxLength: 2000,
        minLines: 2, maxLines: 6, decoration: const InputDecoration(hintText: 'Write a reply')),
      AnonymousChoice(label: 'Reply anonymously', value: _anonymous ?? widget.standing != null,
        note: anonymousChoiceLine(widget.standing, _anonymous ?? widget.standing != null),
        onChanged: (v) => setState(() => _anonymous = v), actions: [
        TextButton(onPressed: () => setState(() => _replying = false), child: const Text('Cancel')),
        FilledButton(key: Key('send-reply-${_p.id}'), onPressed: _sending ? null : _sendReply,
          child: const Text('Reply')),
      ]),
    ]));

  @override
  Widget build(BuildContext context) {
    final line = Theme.of(context).colorScheme.outlineVariant;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      _header(context),
      if (!_collapsed) ...[
        _body(context),
        _actions(context),
        if (_replying) _replyBox(),
        if (_p.replies.isNotEmpty) Stack(children: [
          Padding(padding: const EdgeInsets.only(left: 16), child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [for (final r in _p.replies) PostTile(key: ValueKey(r.id),
              questionId: widget.questionId, post: r, community: widget.community, standing: widget.standing,
              onChanged: widget.onChanged, onReload: widget.onReload)])),
          // The thread line: tap to collapse this post and everything under it. A shortcut for a finger only: the
          // header above does the same, is large enough, and is what screen readers offer.
          Positioned(left: 0, top: 0, bottom: 0, width: 16, child: ExcludeSemantics(
            child: GestureDetector(
              key: Key('thread-line-${_p.id}'),
              behavior: HitTestBehavior.opaque,
              onTap: _toggle,
              child: Center(child: Container(width: 2, color: line))))),
        ]),
      ],
    ]);
  }
}

/// A section of top-level posts (answers, or replies on the question itself).
class PostList extends StatelessWidget {
  const PostList({super.key, required this.questionId, required this.posts,
    required this.onChanged, required this.onReload, this.community, this.standing});

  final String questionId;
  final String? community;
  final String? standing;
  final List<QuestionPost> posts;
  final ValueChanged<QuestionFull> onChanged;
  final Future<void> Function() onReload;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [for (final p in posts) Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        PostTile(key: ValueKey(p.id), questionId: questionId, post: p, community: community,
          standing: standing, onChanged: onChanged, onReload: onReload),
        const Divider(),
      ]))]);
}
