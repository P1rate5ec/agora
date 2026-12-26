import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'ai_client.dart';
import 'ai_common.dart';
import 'prescreen_screen.dart' show Poll;

/// One study room: who takes part, how far it is, the summary and what was said.
class RoomScreen extends StatelessWidget {
  const RoomScreen({super.key, required this.roomId});

  final String roomId;

  @override
  Widget build(BuildContext context) => AiGate(feature: Feature.agents, title: 'Study room',
    child: Scaffold(appBar: AppBar(title: const Text('Study room')),
      body: AgoraLoader<Room>(load: () => aiOf(context).room(roomId),
        builder: (context, r, reload) => Poll(running: r.status == 'running', reload: reload,
          child: _Body(room: r, reload: reload)))));
}

class _Body extends StatefulWidget {
  const _Body({required this.room, required this.reload});

  final Room room;
  final Future<void> Function() reload;

  @override
  State<_Body> createState() => _BodyState();
}

class _BodyState extends State<_Body> with AiBusy {
  Future<void> _do(Future<void> Function() call, {String? done}) async {
    await act(call, done: done);
    if (mounted) await widget.reload();
  }

  /// Declined or taken out: someone who is not in the room may no longer read it, so go back to the list.
  Future<void> _stepOut(Future<void> Function() call, String done) async {
    final nav = Navigator.of(context);
    if (await act(call, done: done) && nav.mounted) nav.pop();
  }

  @override
  Widget build(BuildContext context) {
    final r = widget.room;
    final ai = aiOf(context);
    final theme = Theme.of(context).textTheme;
    final left = r.maxRounds - r.roundsDone;
    final runnable = !busy && r.canRun && r.status != 'running';
    return AiPage(children: [
      Padding(padding: const EdgeInsets.fromLTRB(16, 16, 16, 4),
        child: Semantics(header: true, child: Text(r.name, style: theme.headlineSmall))),
      Para(r.question),
      HelpText('${r.stateWords}. Round ${r.roundsDone} of ${r.maxRounds}.'),
      if (r.status == 'running') ...[
        Semantics(liveRegion: true, child: const Para('The assistants are working. New messages appear here.')),
        const LinearProgressIndicator(semanticsLabel: 'Running'),
      ],
      if (r.waitReason != null && r.status == 'open') Para(r.waitReason!),
      if (r.error != null) Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 4), child: ProblemText(r.error!)),
      const SectionTitle('Who takes part'),
      for (final s in r.seats) ListTile(title: Text('AI · ${s.agent}'),
        subtitle: Text('${s.owner} · ${seatWords[s.status] ?? ''}')),
      problemLine,
      Buttons([
        if (r.createdByMe && r.status != 'done') ...[
          FilledButton(key: const Key('run-round'), onPressed: runnable ? () => _do(() => ai.runRoom(r.id, 1)) : null,
            child: const Text('Run one round')),
          if (left > 1) OutlinedButton(key: const Key('run-all'),
            onPressed: runnable ? () => _do(() => ai.runRoom(r.id, left)) : null, child: const Text('Run to the end')),
        ],
        if (r.mySeat == 'invited') ...[
          FilledButton(onPressed: busy ? null
            : () => _do(() => ai.answerRoom(r.id, 'accept'), done: 'Your assistant joined.'),
            child: const Text('Accept the invitation')),
          OutlinedButton(onPressed: busy ? null : () => _stepOut(() => ai.answerRoom(r.id, 'decline'), 'Declined.'),
            child: const Text('Decline')),
        ],
        if (r.mySeat == 'joined' && !r.createdByMe && r.status != 'done') TextButton(
          onPressed: () async {
            final done = await confirmAndRun(context, title: 'Take your assistant out of this room?',
              action: 'Take it out', problem: aiError, run: () => ai.answerRoom(r.id, 'leave'));
            if (done && context.mounted) Navigator.pop(context);
          },
          child: const Text('Take my assistant out')),
      ]),
      if (r.summary.isNotEmpty) ...[const SectionTitle('Summary'), AiText(r.summary)],
      const SectionTitle('Conversation'),
      if (r.turns.isEmpty) const HelpText('Nothing has been said yet.'),
      for (final t in r.turns) AiText(t.text, label: 'AI · ${t.agent} · round ${t.round}'),
      Padding(padding: const EdgeInsets.symmetric(horizontal: 8), child: ReportContent('agents:room', r.id,
        'this room and what the assistants said', mine: r.createdByMe)),
    ]);
  }
}
