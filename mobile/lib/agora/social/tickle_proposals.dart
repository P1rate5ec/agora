/// Proposals: writing one (next line, continue a branch, fork, rewrite), voting, editing and withdrawing.
library;

import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../widgets/parts.dart';
import 'api/tickles_api.dart';
import 'tickles_list.dart';
import 'widgets.dart';

Future<void> propose(BuildContext context, Tickle t, Future<void> Function() reload,
    {CanonEntry? rewrite, CanonEntry? fork, TickleBranch? branch}) async {
  await push(context, ProposeScreen(tickleId: t.id, rewrite: rewrite, fork: fork, branch: branch));
  await reload();
}

class ProposeScreen extends StatefulWidget {
  const ProposeScreen({super.key, required this.tickleId, this.rewrite, this.fork, this.branch});

  final String tickleId;
  final CanonEntry? rewrite, fork;
  final TickleBranch? branch;

  @override
  State<ProposeScreen> createState() => _ProposeScreenState();
}

class _ProposeScreenState extends State<ProposeScreen> with Busy<ProposeScreen> {
  late final _text = TextEditingController(text: widget.rewrite?.text ?? '');
  final _name = TextEditingController();

  @override
  void dispose() {
    _text.dispose();
    _name.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    final ok = await act(() => ticklesApi(context).propose(widget.tickleId, _text.text.trim(),
      parentCanonId: widget.fork?.id, branchId: widget.branch?.id, replacesCanonId: widget.rewrite?.id,
      branchName: widget.fork == null ? null : _name.text.trim()), doing: 'send your proposal', done: 'Proposal sent');
    if (ok && mounted) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    final title = widget.rewrite != null ? 'Rewrite an entry' : widget.fork != null ? 'Fork the story'
      : widget.branch != null ? 'Continue a branch' : 'Propose the next line';
    return ModuleGate(feature: Feature.tickles, title: title, child: Scaffold(appBar: AppBar(title: Text(title)),
      body: Body([
        if (widget.fork != null) Muted('A new branch after entry ${widget.fork!.position}.'),
        if (widget.branch != null) Muted('Adds to the branch "${widget.branch!.name}".'),
        if (widget.rewrite != null) Muted('Replaces entry ${widget.rewrite!.position} if the group agrees. '
          'The old wording is kept.'),
        if (widget.fork != null) field(_name, 'Name of the branch (optional)', max: 80),
        field(_text, 'Your proposal', lines: 4, max: 2000, key: const Key('proposal-text'),
          onChanged: (_) => setState(() {})),
        const Muted('The group votes on it for up to 14 days.'),
        Buttons([FilledButton(onPressed: busy || _text.text.trim().isEmpty ? null : _send,
          child: const Text('Send proposal'))]),
      ])));
  }
}

const _closedWords = {'threshold': 'It joined the canon', 'outvoted': 'Outvoted', 'expired': 'Ran out of time',
  'superseded': 'Another rewrite was accepted first', 'withdrawn': 'Withdrawn'};

class ProposalBox extends StatefulWidget {
  const ProposalBox({super.key, required this.proposal, required this.reload});

  final Proposal proposal;
  final Future<void> Function() reload;

  @override
  State<ProposalBox> createState() => _ProposalBoxState();
}

class _ProposalBoxState extends State<ProposalBox> with Busy<ProposalBox> {
  Future<void> _then(Future<void> Function() run, String doing) async {
    await act(run, doing: doing);
    // Also after a failure: "voting is closed" means this screen is out of date.
    await widget.reload();
  }

  Future<void> _edit() async {
    final p = widget.proposal;
    final api = ticklesApi(context);
    final text = await askText(context, title: 'Edit your proposal', label: 'Your proposal', action: 'Save',
      body: 'Editing clears the votes: they were for the old words.', initial: p.text, max: 2000, min: 1);
    if (text == null || text == p.text || !mounted) return;
    await _then(() => api.editProposal(p.id, text), 'save it');
  }

  Future<void> _withdraw() async {
    final api = ticklesApi(context);
    if (await confirmAndRun(context, title: 'Withdraw this proposal?', action: 'Withdraw', danger: true,
        run: () => api.withdraw(widget.proposal.id))) {
      await widget.reload();
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = widget.proposal;
    final api = ticklesApi(context);
    final at = p.entryPosition == null ? '' : ' ${p.entryPosition}';
    final what = p.rewrite ? 'Rewrite${at.isEmpty ? '' : ' of entry$at'}'
      : p.fork ? 'Fork${at.isEmpty ? '' : ' after entry$at'}: ${p.branchName ?? 'new branch'}' : null;
    Widget vote(String value, String label) {
      final mine = p.myVote == value;
      return Semantics(selected: mine, child: (mine ? FilledButton.new : OutlinedButton.new)(
        key: Key('vote-$value-${p.id}'),
        onPressed: busy ? null : () => _then(() => api.vote(p.id, mine ? 'clear' : value, p.version), 'vote'),
        child: Text(mine ? '$label (your vote)' : label)));
    }
    return Box(children: [
      ReadText(p.text),
      Muted([?what, if (p.proposerName != null) 'By ${p.proposerName}', if (p.byAgent) 'Written by an AI agent']
        .join(' · ')),
      Muted('Yes ${p.yes} · No ${p.no} · ${p.threshold} yes needed'
        '${p.status == 'open' && p.expiresAt != null ? ' · closes ${dayText(p.expiresAt)}' : ''}'),
      if (p.status != 'open') Muted(_closedWords[p.closeReason] ?? p.status),
      Buttons([
        if (p.canVote) vote('yes', 'Yes'),
        if (p.canVote) vote('no', 'No'),
        if (p.mine && p.status == 'open') TextButton(onPressed: busy ? null : _edit, child: const Text('Edit')),
        if (p.mine && p.status == 'open') TextButton(onPressed: busy ? null : _withdraw, child: const Text('Withdraw')),
        if (!p.mine) TextButton(onPressed: () => reportDialog(context, reasons: reportReasons,
          send: (r, d) => api.report('proposal', p.id, r, d)), child: const Text('Report proposal')),
      ]),
      if (p.canVote && p.myVote != null) const Muted('Tap your vote again to clear it.'),
    ]);
  }
}
