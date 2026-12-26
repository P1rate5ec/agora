/// One disagreement: what happens next, then only the steps the server says this member can take.
library;

import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'api/settleit_api.dart';
import 'settle_claims.dart';
import 'settle_list.dart';
import 'settle_result.dart';
import 'settle_runner.dart';
import 'settle_test.dart';
import 'widgets.dart';

class DisputeScreen extends StatelessWidget {
  const DisputeScreen({super.key, required this.disputeId});

  final String disputeId;

  @override
  Widget build(BuildContext context) => ModuleGate(feature: Feature.settleit, title: 'Settle It', child: Builder(
    builder: (context) => Scaffold(appBar: AppBar(title: const Text('Settle It')),
      body: AgoraLoader<Dispute>(load: () => settleApi(context).get(disputeId),
        builder: (context, d, reload) => Body([
          Semantics(header: true, child: Text(d.topic, style: Theme.of(context).textTheme.titleLarge)),
          _Now(d: d, reload: reload),
          if (d.status == 'running' && d.actions.contains('submit_result')) Buttons([
            FilledButton(onPressed: () async {
              await push(context, ResultFormScreen(dispute: d));
              await reload();
            }, child: const Text('Record the result'))]),
          if (d.result != null) ResultSection(dispute: d, reload: reload),
          if (d.status == 'sealed' || d.status == 'lab_pending') RunnerSection(dispute: d, reload: reload),
          if (d.status != 'invited') TestSection(dispute: d, reload: reload),
          if (d.status != 'invited') ClaimsSection(dispute: d, reload: reload),
          const SizedBox(height: 12),
          ReportContent('settleit:record', d.id, 'this record'),
          if (d.note.isNotEmpty) Muted(d.note),
        ])))));
}

/// What happens next, in plain words.
String nextText(Dispute d) {
  bool has(String a) => d.actions.contains(a);
  if (has('accept')) return 'Accept if you are willing to let one agreed test decide this.';
  return switch (d.status) {
    'invited' => 'They have 14 days to answer.',
    'negotiating' => has('sign') ? 'Read the proposed test closely, then sign it or suggest changes.'
      : has('unsign') ? 'You signed. The test is sealed when the other side signs the same version.'
      : has('propose_test') ? 'Both claims are in. Propose the one test that would decide it.'
      : 'Write your claim. It stays hidden until you have both submitted.',
    'sealed' => has('approve_runner') ? 'Agree to the proposed runner, or ask for someone else.'
      : has('reject_runner') ? 'The other side has to agree to the runner.'
      : 'The test is fixed. Now agree who runs it.',
    'lab_pending' => has('accept_run') || has('decline_run') ? 'Decide whether you will run this test.'
      : 'The runner has 14 days to answer.',
    'running' => has('submit_result') ? 'Run the test as written, then record what happened.'
      : 'The test is being run. You will be told when the result is in.',
    'resulted' => has('acknowledge') || has('contest') ? 'Read the result, then acknowledge it or contest it.'
      : 'The record is complete.',
    _ => 'This one is closed. Nothing more happens.',
  };
}

class _Now extends StatefulWidget {
  const _Now({required this.d, required this.reload});

  final Dispute d;
  final Future<void> Function() reload;

  @override
  State<_Now> createState() => _NowState();
}

class _NowState extends State<_Now> with Busy<_Now> {
  Future<void> _do(Future<void> Function() run) async {
    await act(run);
    await widget.reload();
  }

  Future<void> _confirm(String title, String action, Future<void> Function() run, {String? body}) async {
    if (await confirmAndRun(context, title: title, body: body, action: action, danger: true, run: run)) {
      await widget.reload();
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = widget.d;
    final api = settleApi(context);
    bool has(String a) => d.actions.contains(a);
    final them = d.name(d.them);
    final mineStop = d.stopAskedBy == d.you;
    return Box(children: [
      Text(settleClosed.contains(d.status) ? settleStatus[d.status]! : turnText(d),
        style: Theme.of(context).textTheme.titleMedium),
      Text(nextText(d)),
      Muted([settleStatus[d.status] ?? d.status, '${d.names['A']} and ${d.names['B']}',
        if (d.runnerIs == 'third' && d.names['runner'] != null) 'runner: ${d.names['runner']}',
        if (d.deadline != null && d.status != 'resulted' && !settleClosed.contains(d.status))
          'by ${dayText(d.deadline)}'].join(' · ')),
      if (d.stopAskedBy != null && d.status == 'running') Note('${mineStop ? 'You' : them} asked to stop this test. '
        'It stops only if both agree.'),
      if (d.overdue) const Note('This run is overdue. You can drop it.'),
      Buttons([
        if (has('accept')) FilledButton(onPressed: busy ? null : () => _do(() => api.respondInvite(d.id, true)),
          child: const Text('Accept')),
        if (has('decline')) OutlinedButton(onPressed: () => _confirm('Decline this invitation?', 'Decline',
          () => api.respondInvite(d.id, false)), child: const Text('Decline')),
        if (has('agree_stop')) FilledButton(onPressed: () => _confirm('Stop the test for good?', 'Stop it',
          () => api.withdraw(d.id)), child: const Text('Agree to stop')),
        if (has('keep_running')) OutlinedButton(onPressed: busy ? null : () => _do(() => api.keepRunning(d.id)),
          child: Text(mineStop ? 'Take back my request' : 'Keep it running')),
        if (has('request_stop')) OutlinedButton(onPressed: () => _confirm('Ask the other side to stop it?', 'Ask',
          () => api.withdraw(d.id)), child: const Text('Ask to stop the test')),
        if (has('reject_runner') && d.status == 'running') OutlinedButton(onPressed: () => _confirm(
          'Release this runner and choose another?', 'Release', () => api.rejectRunner(d.id)),
          child: const Text('Release the runner')),
        if (has('step_down')) OutlinedButton(onPressed: () async {
          if (await confirmAndRun(context, title: 'Step down as the runner?', action: 'Step down', danger: true,
              run: () => api.stepDown(d.id)) && context.mounted) {
            Navigator.pop(context);  // a runner who steps down no longer sees it
          }
        }, child: const Text('I cannot run it after all')),
        if (has('withdraw')) TextButton(onPressed: () => _confirm('Withdraw from this disagreement?', 'Withdraw',
          () => api.withdraw(d.id), body: 'This cannot be undone.'), child: const Text('Withdraw')),
      ]),
    ]);
  }
}
