/// Who runs the sealed test: one of the two, or an independent person both agree to. A fee for a runner is a
/// payment, so it is set and agreed on the website only.
library;

import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../widgets/parts.dart';
import 'api/settleit_api.dart';
import 'settle_list.dart';
import 'widgets.dart';

class RunnerSection extends StatefulWidget {
  const RunnerSection({super.key, required this.dispute, required this.reload});

  final Dispute dispute;
  final Future<void> Function() reload;

  @override
  State<RunnerSection> createState() => _RunnerSectionState();
}

class _RunnerSectionState extends State<RunnerSection> with Busy<RunnerSection> {
  Future<void> _do(Future<void> Function() run) async {
    await act(run);
    await widget.reload();
  }

  @override
  Widget build(BuildContext context) {
    final d = widget.dispute;
    final api = settleApi(context);
    bool has(String a) => d.actions.contains(a);
    final me = d.you == 'B' ? d.partyB : d.partyA, them = d.you == 'B' ? d.partyA : d.partyB;
    final who = d.runnerIs == null ? null : d.runnerIs == 'third' ? d.names['runner'] : d.name(d.runnerIs);
    final asked = has('accept_run') || has('decline_run');
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const Heading('Who runs it'),
      Box(children: [
        if (who != null) Text('${d.status == 'sealed' ? 'Proposed' : 'Asked'}: $who'),
        if (d.hasFee) const Muted('This comes with a fee, which is arranged on the Agora website. Answer there.'),
        if (asked) const Text('You are asked to run this test. Read it below. You record what happened; you do not '
          'decide who was right.'),
        if (has('choose_runner') && who == null) ...[
          const Muted('Either of you can run it (the other side still has to agree), or someone independent.'),
          Buttons([
            FilledButton(onPressed: busy ? null : () => _do(() => api.proposeRunner(d.id, me)),
              child: const Text('I will run it')),
            OutlinedButton(onPressed: busy ? null : () => _do(() => api.proposeRunner(d.id, them)),
              child: Text('${d.names[d.them]} runs it')),
            OutlinedButton(onPressed: () async {
              await push(context, RunnerSearchScreen(disputeId: d.id));
              await widget.reload();
            }, child: const Text('Someone independent')),
          ]),
        ],
        Buttons([
          if (has('approve_runner') && !d.hasFee) FilledButton(
            onPressed: busy ? null : () => _do(() => api.approveRunner(d.id)), child: const Text('Agree')),
          if (has('reject_runner')) OutlinedButton(onPressed: () async {
            if (await confirmAndRun(context, title: 'Turn this runner down?', action: 'Turn down', danger: true,
                run: () => api.rejectRunner(d.id))) {
              await widget.reload();
            }
          }, child: const Text('Choose someone else')),
          if (has('accept_run') && !d.hasFee) FilledButton(
            onPressed: busy ? null : () => _do(() => api.answerRun(d.id, true)), child: const Text('I will run it')),
          if (has('decline_run')) OutlinedButton(onPressed: () async {
            if (await confirmAndRun(context, title: 'Decline to run this test?', action: 'Decline', danger: true,
                run: () => api.answerRun(d.id, false)) && context.mounted) {
              Navigator.pop(context);  // a runner who declines no longer sees it
            }
          }, child: const Text('Decline')),
        ]),
      ]),
    ]);
  }
}

class RunnerSearchScreen extends StatefulWidget {
  const RunnerSearchScreen({super.key, required this.disputeId});

  final String disputeId;

  @override
  State<RunnerSearchScreen> createState() => _RunnerSearchScreenState();
}

class _RunnerSearchScreenState extends State<RunnerSearchScreen> {
  final _q = TextEditingController();
  String _asked = '';

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  void _search() => setState(() => _asked = _q.text.trim());

  @override
  Widget build(BuildContext context) => ModuleGate(feature: Feature.settleit, title: 'Someone independent',
    child: Builder(builder: (context) => Scaffold(appBar: AppBar(title: const Text('Someone independent')),
      body: Column(children: [
        Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 0), child: TextField(controller: _q, maxLength: 200,
          textInputAction: TextInputAction.search, onSubmitted: (_) => _search(),
          decoration: InputDecoration(labelText: 'Skill or field', counterText: '',
            suffixIcon: IconButton(tooltip: 'Search', icon: const Icon(Icons.search), onPressed: _search)))),
        Expanded(child: LoadList<List<(String, String, String)>>(key: ValueKey(_asked),
          load: () => settleApi(context).candidates(widget.disputeId, _asked),
          builder: (context, people, _) => [
            const Muted('Only people with no detectable tie to either of you are listed: no connection, shared '
              'group or shared paper.'),
            if (people.isEmpty) const Padding(padding: EdgeInsets.all(24), child: Text('Nobody independent was '
              'found. Try other words, or agree that one of you runs it.', textAlign: TextAlign.center)),
            for (final (id, name, why) in people) OpenRow(title: name.isEmpty ? 'A member' : name,
              lines: [if (why.isNotEmpty) why, 'Tap to propose them'],
              onTap: () async {
                final api = settleApi(context);
                if (await confirmAndRun(context, title: 'Propose ${name.isEmpty ? 'this person' : name}?',
                    body: 'The other side has to agree, and then they have to accept.', action: 'Propose',
                    run: () => api.proposeRunner(widget.disputeId, id)) && context.mounted) {
                  Navigator.pop(context);
                }
              }),
          ])),
      ]))));
}
