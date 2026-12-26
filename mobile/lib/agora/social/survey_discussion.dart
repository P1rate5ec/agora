/// Likes, dislikes and comments on one survey. Comments carry pen names only.
library;

import 'package:material_ui/material_ui.dart';

import '../widgets/parts.dart';
import 'api/surveys_api.dart';
import 'surveys_home.dart';
import 'widgets.dart';

class Discussion extends StatefulWidget {
  const Discussion({super.key, required this.surveyId});

  final String surveyId;

  @override
  State<Discussion> createState() => _DiscussionState();
}

class _DiscussionState extends State<Discussion> with Busy<Discussion> {
  final _comment = TextEditingController();
  Reactions? _reactions;
  List<SurveyComment>? _comments;
  Object? _problem;
  bool _started = false;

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
    _comment.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    final api = surveysApi(context);
    setState(() => _problem = null);
    try {
      final r = await api.reaction(widget.surveyId);
      final c = await api.comments(widget.surveyId);
      if (mounted) setState(() { _reactions = r; _comments = c; });
    } catch (e) {
      if (mounted) setState(() => _problem = e);
    }
  }

  Future<void> _post() async {
    final text = _comment.text.trim();
    if (text.isEmpty) return;
    if (await act(() => surveysApi(context).addComment(widget.surveyId, text), doing: 'post your comment') && mounted) {
      _comment.clear();
      await _load();
    }
  }

  @override
  Widget build(BuildContext context) {
    final api = surveysApi(context);
    final r = _reactions;
    final comments = _comments;
    Widget vote(String value, String label, int count) => Semantics(selected: r!.mine == value,
      child: (r.mine == value ? FilledButton.new : OutlinedButton.new)(onPressed: busy ? null : () => act(() async {
          final next = await api.react(widget.surveyId, r.mine == value ? 'none' : value);
          if (mounted) setState(() => _reactions = next);
        }, doing: 'save that'), child: Text('$label ($count)')));
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const Heading('Discussion'),
      if (_problem != null) partProblem("Couldn't load the discussion", _problem!, _load)
      else if (r == null || comments == null) const Center(child: CircularProgressIndicator(
        semanticsLabel: 'Loading comments'))
      else ...[
        Buttons([vote('like', 'Like', r.likes), vote('dislike', 'Dislike', r.dislikes)]),
        if (comments.isEmpty) const Muted('No comments yet.'),
        for (final c in comments) Box(children: [
          Text(c.author, style: Theme.of(context).textTheme.titleSmall),
          Muted(agoWords(c.createdAt)),
          Text(c.text),
          Buttons([c.mine
            ? TextButton(onPressed: () async {
                if (await confirmAndRun(context, title: 'Delete your comment?', action: 'Delete', danger: true,
                    run: () => api.removeComment(c.id))) {
                  await _load();
                }
              }, child: const Text('Delete comment'))
            : TextButton(onPressed: () async {
                final why = await askText(context, title: 'Report this comment', label: 'What is wrong with it?',
                  action: 'Send report', max: 200, min: 1);
                if (why != null && mounted) {
                  await act(() => api.reportComment(c.id, why), doing: 'send the report',
                    done: 'Report sent to moderators');
                }
              }, child: Text('Report', semanticsLabel: 'Report the comment by ${c.author}'))]),
        ]),
        field(_comment, 'Comment', lines: 2, max: 2000, key: const Key('survey-comment')),
        const Muted('Comments show your pen name. A comment can show that you took part.'),
        Buttons([OutlinedButton(onPressed: busy ? null : _post, child: const Text('Post comment'))]),
      ],
    ]);
  }
}
