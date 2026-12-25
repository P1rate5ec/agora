import 'package:material_ui/material_ui.dart';

import '../api/questions.dart';
import '../services.dart';
import '../theme.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';

/// Small pieces shared by the Questions screens (list, page, ask form).

/// The server's own words for a failed call when they are written for people (e.g. a community rule),
/// else a plain-language line (widgets/errors.dart).
String questionsError(Object e) => friendlyError(e);

Future<void> showQuestionsError(BuildContext context, Object e) async {
  if (context.mounted) showAgoraSnack(context, questionsError(e));
}

/// "5m", "3h", "2d", or a date.
String agoShort(DateTime? t, {DateTime? now}) {
  if (t == null) return '';
  final d = (now ?? DateTime.now()).difference(t.toLocal());
  if (d.inMinutes < 1) return 'now';
  if (d.inHours < 1) return '${d.inMinutes}m';
  if (d.inDays < 1) return '${d.inHours}h';
  if (d.inDays < 30) return '${d.inDays}d';
  final l = t.toLocal();
  return '${l.year}-${l.month.toString().padLeft(2, '0')}-${l.day.toString().padLeft(2, '0')}';
}

/// Up arrow, net score, down arrow. Tapping the active arrow again clears the vote.
/// Shows what the server answers (`{score, my_vote}`); keeps the old state on failure.
class VoteControl extends StatefulWidget {
  const VoteControl({super.key, required this.targetId, required this.score, required this.myVote,
    required this.enabled, required this.onVote, this.vertical = true});

  final String targetId;
  final int score;
  final int myVote;
  final bool enabled;
  final Future<VoteResult> Function(int value) onVote;
  final bool vertical;

  @override
  State<VoteControl> createState() => _VoteControlState();
}

class _VoteControlState extends State<VoteControl> {
  late int _score = widget.score;
  late int _mine = widget.myVote;
  bool _busy = false;

  @override
  void didUpdateWidget(VoteControl old) {
    super.didUpdateWidget(old);
    if (old.score != widget.score || old.myVote != widget.myVote) {
      _score = widget.score;
      _mine = widget.myVote;
    }
  }

  Future<void> _vote(int value) async {
    if (_busy) return;
    final next = _mine == value ? 0 : value;
    setState(() => _busy = true);
    try {
      final r = await widget.onVote(next);
      if (mounted) setState(() { _score = r.score; _mine = r.myVote; });
    } catch (e) {
      if (mounted) await showQuestionsError(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final on = widget.enabled && !_busy;
    Widget arrow(int value) {
      final active = _mine == value;
      final color = active ? (value > 0 ? scheme.primary : scheme.secondary) : scheme.onSurfaceVariant;
      return IconButton(
        key: Key('vote-${value > 0 ? 'up' : 'down'}-${widget.targetId}'),
        tooltip: value > 0 ? 'Upvote' : 'Downvote',
        isSelected: active,
        icon: Icon(value > 0 ? Icons.arrow_upward : Icons.arrow_downward, size: 18, color: color),
        onPressed: on ? () => _vote(value) : null);
    }
    final score = Text('$_score', key: Key('score-${widget.targetId}'),
      style: TextStyle(fontWeight: FontWeight.w700,
        color: _mine > 0 ? scheme.primary : _mine < 0 ? scheme.secondary : null));
    final children = [arrow(1), score, arrow(-1)];
    return widget.vertical
      ? Column(mainAxisSize: MainAxisSize.min, children: children)
      : Row(mainAxisSize: MainAxisSize.min, children: children);
  }
}

/// `a/<slug>` chip; tappable when [onTap] is set.
class CommunityTag extends StatelessWidget {
  const CommunityTag(this.community, {super.key, this.onTap});

  final QuestionCommunity community;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => SmallTap(
    onTap: onTap,
    child: Text(community.label, style: TextStyle(
      color: Theme.of(context).colorScheme.primary, fontWeight: FontWeight.w600)));
}

/// "Solved" marker (accepted answer exists / this answer is accepted).
class SolvedBadge extends StatelessWidget {
  const SolvedBadge({super.key, this.label = 'Solved'});

  final String label;

  @override
  Widget build(BuildContext context) {
    final green = Theme.of(context).extension<AgoraColors>()?.green
      ?? Theme.of(context).colorScheme.primary;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
      decoration: BoxDecoration(border: Border.all(color: green),
        borderRadius: BorderRadius.circular(AgoraBrand.radiusSm)),
      child: Text(label, style: TextStyle(color: green, fontSize: AgoraBrand.readingSize, fontWeight: FontWeight.w600)));
  }
}

/// Reason + details for `POST .../report`.
class QuestionReportDialog extends StatefulWidget {
  const QuestionReportDialog({super.key});

  @override
  State<QuestionReportDialog> createState() => _QuestionReportDialogState();
}

class _QuestionReportDialogState extends State<QuestionReportDialog> {
  String _reason = questionReportReasons.first;
  final _details = TextEditingController();

  @override
  void dispose() {
    _details.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Report'),
    content: Column(mainAxisSize: MainAxisSize.min, children: [
      DropdownButton<String>(value: _reason, isExpanded: true,
        items: [for (final r in questionReportReasons)
          DropdownMenuItem(value: r, child: Text(r[0].toUpperCase() + r.substring(1)))],
        onChanged: (v) => setState(() => _reason = v ?? _reason)),
      TextField(controller: _details, maxLength: 2000, maxLines: 3,
        decoration: const InputDecoration(hintText: 'Details (optional)')),
    ]),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
      FilledButton(onPressed: () => Navigator.pop(context, (_reason, _details.text.trim())),
        child: const Text('Send report')),
    ]);
}

/// Asks for a reason, then calls [send]. Snack on success or with the server's message.
Future<void> reportQuestionContent(BuildContext context,
    Future<void> Function(String reason, String details) send) async {
  final r = await showDialog<(String, String)>(context: context,
    builder: (_) => const QuestionReportDialog());
  if (r == null || !context.mounted) return;
  try {
    await send(r.$1, r.$2);
    if (context.mounted) showAgoraSnack(context, 'Report sent to moderators');
  } catch (e) {
    if (context.mounted) await showQuestionsError(context, e);
  }
}

/// Edit one text (post body); returns the new text or null.
Future<String?> editTextDialog(BuildContext context, {required String title,
    required String initial, int maxLength = 10000}) =>
  showDialog<String>(context: context, builder: (c) => _EditTextDialog(
    title: title, initial: initial, maxLength: maxLength));

class _EditTextDialog extends StatefulWidget {
  const _EditTextDialog({required this.title, required this.initial, required this.maxLength});

  final String title;
  final String initial;
  final int maxLength;

  @override
  State<_EditTextDialog> createState() => _EditTextDialogState();
}

class _EditTextDialogState extends State<_EditTextDialog> {
  late final _text = TextEditingController(text: widget.initial);

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text(widget.title),
    content: TextField(key: const Key('edit-text'), controller: _text, maxLines: 6, minLines: 3,
      maxLength: widget.maxLength),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
      FilledButton(onPressed: () {
        final t = _text.text.trim();
        if (t.isNotEmpty) Navigator.pop(context, t);
      }, child: const Text('Save')),
    ]);
}

Future<bool> confirmQuestionsDialog(BuildContext context, String title, String body,
    {String action = 'Delete'}) async =>
  await showDialog<bool>(context: context, builder: (c) => AlertDialog(
    title: Text(title), content: Text(body),
    actions: [
      TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Cancel')),
      FilledButton(onPressed: () => Navigator.pop(c, true), child: Text(action)),
    ])) == true;

/// Small rank chip from Radiants next to a name (`author.flair.label`); nothing when there is none.
class FlairChip extends StatelessWidget {
  const FlairChip(this.label, {super.key});

  final String label;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 5),
      decoration: BoxDecoration(color: scheme.secondaryContainer,
        borderRadius: BorderRadius.circular(AgoraBrand.radiusSm)),
      child: Text(label, style: TextStyle(fontSize: AgoraBrand.readingSize, color: scheme.onSecondaryContainer)));
  }
}

/// The line beside the post button when this member is already unnamed on the thread (the web's `choiceLine`).
String? anonymousChoiceLine(String? standing, bool anonymous) {
  if (standing == null) return null;
  if (anonymous) return 'Posting anonymously.';
  return standing == 'asker' ? 'Posting with your name. This may show that you asked this.'
    : 'Posting with your name. This may show which anonymous posts here are yours.';
}

/// Name, then the flair chip when the author has one (never on anonymous authors: the model drops it).
List<Widget> authorLabel(QuestionAuthor? a, {TextStyle? style, String suffix = ''}) => [
  Text('${a?.label ?? '[deleted]'}$suffix', style: style),
  if (a?.flair != null) FlairChip(a!.flair!),
];

/// Asks for an optional reason; returns it (possibly empty), or null when cancelled.
Future<String?> reasonDialog(BuildContext context, {required String title, String? body,
    required String action, int maxLength = 200}) =>
  showDialog<String>(context: context, builder: (_) => _ReasonDialog(title: title, body: body,
    action: action, maxLength: maxLength));

class _ReasonDialog extends StatefulWidget {
  const _ReasonDialog({required this.title, this.body, required this.action, required this.maxLength});

  final String title;
  final String? body;
  final String action;
  final int maxLength;

  @override
  State<_ReasonDialog> createState() => _ReasonDialogState();
}

class _ReasonDialogState extends State<_ReasonDialog> {
  final _text = TextEditingController();

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text(widget.title),
    content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
      if (widget.body != null) Padding(padding: const EdgeInsets.only(bottom: 8), child: Text(widget.body!)),
      TextField(key: const Key('reason-text'), controller: _text, maxLength: widget.maxLength,
        maxLines: 3, minLines: 1, decoration: const InputDecoration(hintText: 'Reason (shown to the writer)')),
    ]),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
      FilledButton(key: const Key('reason-confirm'), onPressed: () => Navigator.pop(context, _text.text.trim()),
        child: Text(widget.action)),
    ]);
}

/// Private bookmark on a question: only the member sees what they save. Reverts when saving fails.
class SaveQuestionButton extends StatefulWidget {
  const SaveQuestionButton({super.key, required this.question});

  final QuestionBrief question;

  @override
  State<SaveQuestionButton> createState() => _SaveQuestionButtonState();
}

class _SaveQuestionButtonState extends State<SaveQuestionButton> {
  late bool _on = widget.question.saved;
  bool _busy = false;

  @override
  void didUpdateWidget(SaveQuestionButton old) {
    super.didUpdateWidget(old);
    if (!identical(old.question, widget.question)) _on = widget.question.saved;
  }

  Future<void> _toggle() async {
    if (_busy) return;
    final next = !_on;
    setState(() { _on = next; _busy = true; });
    try {
      await AgoraScope.of(context).agora.questions.save(widget.question.id, on: next);
      if (mounted) showAgoraSnack(context, next ? 'Saved. Find it under Questions, Saved.' : 'Removed from saved.');
    } catch (e) {
      if (mounted) {
        setState(() => _on = !next);
        await showQuestionsError(context, e);
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => IconButton(key: Key('save-${widget.question.id}'), onPressed: _toggle,
    isSelected: _on, tooltip: _on ? 'Remove from saved' : 'Save', iconSize: 20,
    icon: Icon(_on ? Icons.bookmark : Icons.bookmark_border));
}
