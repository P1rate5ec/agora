import 'package:material_ui/material_ui.dart';

import '../api/questions.dart';
import '../services.dart';
import '../widgets/parts.dart';
import 'questions_ask.dart';
import 'questions_community.dart';
import 'questions_thread.dart';
import 'questions_widgets.dart';
import '../theme.dart';

/// One question: votes, body, answer box, then answers (accepted one pinned on
/// top by the server) with nested replies that collapse.
class QuestionDetailScreen extends StatefulWidget {
  const QuestionDetailScreen({super.key, required this.questionId});

  final String questionId;

  @override
  State<QuestionDetailScreen> createState() => _QuestionDetailScreenState();
}

class _QuestionDetailScreenState extends State<QuestionDetailScreen> {
  QuestionFull? _q;
  Object? _error;
  bool _started = false;
  String _sort = 'best';
  /// What the person set the switch to; null until they touch it, so it follows `reply_anonymous`.
  bool? _anonymous;
  bool _sending = false;
  String? _answerError;
  final _answer = TextEditingController();

  QuestionsClient get _api => AgoraScope.of(context).agora.questions;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _load();
    }
  }

  @override
  void dispose() {
    _answer.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final q = await _api.get(widget.questionId, sort: _sort);
      if (mounted) setState(() { _q = q; _error = null; });
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  void _changed(QuestionFull q) => setState(() => _q = q);

  Future<void> _postAnswer() async {
    final text = _answer.text.trim();
    if (text.isEmpty || _sending) return;
    setState(() { _sending = true; _answerError = null; });
    try {
      final q = await _api.write(widget.questionId, text,
        anonymous: _anonymous ?? (_q?.replyAnonymous != null ? true : null));
      if (!mounted) return;
      _answer.clear();
      setState(() { _q = q; _anonymous = null; });
    } catch (e) {
      if (mounted) setState(() => _answerError = questionsError(e));
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _follow(bool on) async {
    try {
      await _api.follow(widget.questionId, on: on);
      await _load();
    } catch (e) {
      if (mounted) await showQuestionsError(context, e);
    }
  }

  Future<void> _menu(String action) async {
    final q = _q;
    if (q == null) return;
    try {
      switch (action) {
        case 'edit':
          final edited = await Navigator.of(context).push(MaterialPageRoute<QuestionFull>(
            builder: (_) => AskQuestionScreen(editing: q)));
          if (edited != null && mounted) setState(() => _q = edited);
        case 'close':
          final closed = q.brief.status == 'closed';
          _changed(await _api.close(q.id, on: !closed));
        case 'delete':
          if (!await confirmQuestionsDialog(context, 'Delete this question?',
              'It cannot be brought back.')) {
            return;
          }
          await _api.delete(q.id);
          if (mounted) Navigator.of(context).pop(true);
        case 'report':
          await reportQuestionContent(context,
            (reason, details) => _api.report(q.id, reason: reason, details: details));
      }
    } catch (e) {
      if (mounted) await showQuestionsError(context, e);
    }
  }

  List<Widget> _header(BuildContext context, QuestionFull q) {
    final theme = Theme.of(context);
    final b = q.brief;
    final muted = TextStyle(color: theme.colorScheme.onSurfaceVariant, fontSize: AgoraBrand.readingSize);
    final note = switch (b.status) {
      'closed' => 'Closed: no new answers.',
      'removed' => 'Removed by moderators${b.removedReason == null ? '' : ': ${b.removedReason}'}.',
      'deleted' => 'This question was deleted.',
      _ => null,
    };
    return [
      Wrap(spacing: 8, runSpacing: 4, children: [
        for (final c in b.communities) CommunityTag(c),
        if (b.groupName != null) Text('Group: ${b.groupName}', style: muted),
        if (b.audience == 'connections') Text('Connections only', style: muted),
      ]),
      const SizedBox(height: 6),
      Text(b.title, style: theme.textTheme.titleLarge),
      const SizedBox(height: 4),
      Wrap(spacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
        ...authorLabel(b.author, style: muted),
        Text('${agoShort(b.createdAt)}${b.editedAt != null ? ' (edited)' : ''}', style: muted),
      ]),
      if (note != null) Padding(padding: const EdgeInsets.only(top: 6),
        child: Text(note, style: muted.copyWith(fontStyle: FontStyle.italic))),
      if (q.body.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 12),
        child: ReadText(q.body)),
      if (b.tags.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8),
        child: Wrap(spacing: 8, children: [for (final t in b.tags) Text('#$t', style: muted)])),
      const SizedBox(height: 8),
      Wrap(crossAxisAlignment: WrapCrossAlignment.center, spacing: 8, children: [
        VoteControl(targetId: b.id, score: b.score, myVote: b.myVote, enabled: q.can.vote,
          vertical: false, onVote: (v) => _api.vote(b.id, v)),
        Text('${b.answerCount} ${b.answerCount == 1 ? 'answer' : 'answers'}'),
        if (b.answered) const SolvedBadge(),
        if (q.can.follow) OutlinedButton(key: const Key('follow-question'),
          onPressed: () => _follow(!b.following),
          child: Text(b.following ? 'Following' : 'Follow')),
        if (b.status == 'open' || b.status == 'closed' || b.saved) SaveQuestionButton(question: b),
      ]),
    ];
  }

  Widget _answerBox(String? standing) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    TextField(key: const Key('answer-field'), controller: _answer, maxLength: 10000,
      minLines: 3, maxLines: 10, decoration: const InputDecoration(hintText: 'Write an answer')),
    AnonymousChoice(key: const Key('answer-anonymous'), label: 'Answer anonymously',
      value: _anonymous ?? standing != null,
      note: anonymousChoiceLine(standing, _anonymous ?? standing != null),
      onChanged: (v) => setState(() => _anonymous = v), actions: [
        FilledButton(key: const Key('post-answer'), onPressed: _sending ? null : _postAnswer,
          child: const Text('Post answer')),
      ]),
    if (_answerError != null) Text(_answerError!, key: const Key('answer-error'),
      style: TextStyle(color: Theme.of(context).colorScheme.error)),
  ]);

  @override
  Widget build(BuildContext context) {
    final q = _q;
    return Scaffold(
      appBar: AppBar(title: const Text('Question'), actions: [
        if (q != null && q.can.moderate && q.brief.community != null) CommunityAdminMenu(
          slug: q.brief.community!.slug, kind: 'question', targetId: q.id,
          removed: q.brief.status == 'removed', onDone: _load),
        if (q != null) PopupMenuButton<String>(
          key: const Key('question-menu'),
          tooltip: 'More', onSelected: _menu,
          itemBuilder: (_) => [
            if (q.can.edit) const PopupMenuItem(value: 'edit', child: Text('Edit')),
            if (q.can.close) PopupMenuItem(value: 'close',
              child: Text(q.brief.status == 'closed' ? 'Reopen' : 'Close')),
            if (q.can.delete) const PopupMenuItem(value: 'delete', child: Text('Delete')),
            if (!q.brief.mine) const PopupMenuItem(value: 'report', child: Text('Report')),
          ]),
      ]),
      body: q == null
        ? (_error == null
            ? const Center(child: CircularProgressIndicator())
            : Center(child: Padding(padding: const EdgeInsets.all(24), child: Column(
                mainAxisSize: MainAxisSize.min, children: [
                  Text('Could not load: ${questionsError(_error!)}', textAlign: TextAlign.center),
                  const SizedBox(height: 12),
                  FilledButton(onPressed: _load, child: const Text('Try again')),
                ]))))
        : RefreshIndicator(onRefresh: _load, child: ListView(children: [
            Padding(padding: const EdgeInsets.all(16), child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                ..._header(context, q),
                if (q.can.answer) ...[const SizedBox(height: 12), _answerBox(q.replyAnonymous)],
              ])),
            if (q.replies.isNotEmpty) ...[
              const Padding(padding: EdgeInsets.fromLTRB(16, 0, 16, 4),
                child: Text('Replies to the question', style: TextStyle(fontWeight: FontWeight.w600))),
              PostList(questionId: q.id, posts: q.replies, onChanged: _changed, onReload: _load,
                standing: q.replyAnonymous,
                community: q.brief.community?.slug),
            ],
            Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: Wrap(
              crossAxisAlignment: WrapCrossAlignment.center, spacing: 16, children: [
              Text('${q.answers.length} ${q.answers.length == 1 ? 'answer' : 'answers'}',
                style: const TextStyle(fontWeight: FontWeight.w600)),
              const Text('Sort:'),
              DropdownButton<String>(key: const Key('comment-sort'), value: _sort,
                isExpanded: MediaQuery.textScalerOf(context).scale(10) > 13,
                items: [for (final s in commentSorts)
                  DropdownMenuItem(value: s, child: Text(s[0].toUpperCase() + s.substring(1)))],
                onChanged: (v) {
                  if (v == null || v == _sort) return;
                  setState(() => _sort = v);
                  _load();
                }),
            ])),
            const Divider(),
            if (q.answers.isEmpty) const Padding(padding: EdgeInsets.all(24),
              child: Text('No answers yet.', textAlign: TextAlign.center)),
            PostList(questionId: q.id, posts: q.answers, onChanged: _changed, onReload: _load,
              standing: q.replyAnonymous,
              community: q.brief.community?.slug),
            const SizedBox(height: 48),
          ])));
  }
}

/// Opens a question page; true when the question was deleted there.
Future<bool> openQuestion(BuildContext context, String id) async =>
  await Navigator.of(context).push(MaterialPageRoute<bool>(
    builder: (_) => QuestionDetailScreen(questionId: id))) == true;
