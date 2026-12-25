import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../screens/questions_detail.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'ai_client.dart';
import 'ai_common.dart';

/// Everything an AI wrote that waits for the member: the built-in assistant and connected AI apps in one list.
/// The member reads the whole text, sees who it goes to, may edit it, and only then approves or rejects it.
class ApprovalsScreen extends StatelessWidget {
  const ApprovalsScreen({super.key});

  @override
  Widget build(BuildContext context) => const AiGate(feature: Feature.agents, title: 'AI drafts',
    child: DefaultTabController(length: 2, child: _Approvals()));
}

class _Approvals extends StatelessWidget {
  const _Approvals();

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('AI drafts'),
      bottom: const TabBar(tabs: [Tab(text: 'Waiting'), Tab(text: 'Decided')])),
    body: const TabBarView(children: [_List(pending: true), _List(pending: false)]));
}

class _List extends StatefulWidget {
  const _List({required this.pending});

  final bool pending;

  @override
  State<_List> createState() => _ListState();
}

class _ListState extends State<_List> with AutomaticKeepAliveClientMixin {
  /// What the member typed, per draft, so a reload of the list does not undo it.
  final Map<String, TextEditingController> _texts = {};

  /// Only the waiting list (with what was typed) stays; the history is read again when it is opened.
  @override
  bool get wantKeepAlive => widget.pending;

  @override
  void dispose() {
    for (final c in _texts.values) {
      c.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    return AgoraLoader<List<Approval>>(
      load: () => aiOf(context).approvals(pending: widget.pending),
      builder: (context, items, reload) => AiPage(children: [
        if (items.isEmpty) Para(widget.pending
          ? 'Nothing is waiting. When an AI writes a draft for you, it appears here. Nothing is sent without you.'
          : 'Nothing decided yet.'),
        for (final a in items) _Card(key: ValueKey(a.id), item: a, reload: reload,
          text: _texts.putIfAbsent(a.id, () => TextEditingController(text: a.text ?? ''))),
      ]));
  }
}

class _Card extends StatelessWidget {
  const _Card({super.key, required this.item, required this.text, required this.reload});

  final Approval item;
  final TextEditingController text;
  final Future<void> Function() reload;

  Future<void> _decide(BuildContext context, bool approve) async {
    final a = item;
    final ai = aiOf(context);
    final messenger = ScaffoldMessenger.maybeOf(context);
    final to = a.destination;
    final edited = a.editable && a.text != null && text.text != a.text;
    final done = await confirmAndRun(context,
      title: approve ? '${a.actionLabel} under your name?' : 'Throw this draft away?',
      body: approve && to.isNotEmpty ? 'It goes to: $to.' : null,
      action: approve ? 'Yes, approve' : 'Reject it', danger: !approve, problem: aiError,
      run: () => approve ? ai.approve(a, text: edited ? text.text : null) : ai.reject(a));
    if (done) {
      messenger?.showSnackBar(SnackBar(content: Text(approve
        ? 'Done: ${a.actionLabel.toLowerCase()}${to.isEmpty ? '' : ' ($to)'}.' : 'Rejected. Nothing was sent.')));
    }
    // Also after a problem: the list then says why it can no longer be sent.
    await reload();
  }

  @override
  Widget build(BuildContext context) {
    final a = item;
    final theme = Theme.of(context).textTheme;
    final editable = a.pending && a.editable && a.text != null;
    return Card(margin: const EdgeInsets.fromLTRB(12, 12, 12, 0), child: Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 4),
          child: Semantics(header: true, child: Text(a.actionLabel, style: theme.titleMedium))),
        if (!a.pending) Para(a.statusWords, style: theme.labelMedium),
        Para('AI · Written by ${a.agentName}'
          '${a.agentExternal ? ' (an AI app you connected)' : ' (your Agora assistant)'}', style: theme.bodySmall),
        if (a.destination.isNotEmpty) Para('Goes to: ${a.destination}'),
        if (a.questionId case final String q) Align(alignment: AlignmentDirectional.centerStart,
          child: TextButton(onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(
              builder: (_) => QuestionDetailScreen(questionId: q))),
            child: Text('About: ${a.contextTitle ?? 'a question'}'))),
        if (a.text == null) const Para('There is no text: approving does the action above.')
        else if (editable) Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 0), child: TextField(
          key: Key('draft-${a.id}'), controller: text, minLines: 3, maxLines: null, maxLength: 8000,
          keyboardType: TextInputType.multiline,
          decoration: const InputDecoration(labelText: 'Draft (you can change it)', border: OutlineInputBorder())))
        else Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 4), child: ReadText(a.text!)),
        HelpText('Drafted ${timeText(a.createdAt)}'
          '${a.pending && a.expiresAt != null ? '. Expires ${timeText(a.expiresAt)}' : ''}'),
        if (a.failReason != null) Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 4),
          child: ProblemText(a.failReason!)),
        if (a.pending) ListenableBuilder(listenable: text, builder: (context, _) {
          final edited = editable && text.text != a.text;
          return Buttons([
            FilledButton(key: Key('approve-${a.id}'),
              onPressed: a.failReason != null || (editable && text.text.trim().isEmpty)
                ? null : () => _decide(context, true),
              child: Text(edited ? 'Approve my version' : 'Approve')),
            OutlinedButton(key: Key('reject-${a.id}'), onPressed: () => _decide(context, false),
              child: const Text('Reject')),
            if (edited) TextButton(onPressed: () => text.text = a.text ?? '', child: const Text('Undo my changes')),
          ]);
        }),
      ])));
  }
}
