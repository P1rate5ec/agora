/// The two claims. The other side's stays hidden until both are in (the server sends nothing until then).
library;

import 'package:material_ui/material_ui.dart';

import 'api/settleit_api.dart';
import 'settle_list.dart';
import 'widgets.dart';

class ClaimsSection extends StatelessWidget {
  const ClaimsSection({super.key, required this.dispute, required this.reload});

  final Dispute dispute;
  final Future<void> Function() reload;

  @override
  Widget build(BuildContext context) {
    final d = dispute;
    final order = d.you == 'runner' ? const ['A', 'B'] : [d.you, d.them];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const Heading('Claims and predictions'),
      if (d.status == 'negotiating' && d.claims.values.any((c) => c.hidden))
        const Note('Each claim stays hidden until you have both submitted, so neither of you can copy the other.'),
      for (final slot in order)
        if (d.claims[slot] case final Claim c) Box(children: [
          Text(d.name(slot), style: Theme.of(context).textTheme.titleSmall),
          if (c.revised) const Muted('Edited after both were shown'),
          if (slot == d.you && d.actions.contains('write_claim'))
            _MyClaim(key: ValueKey('${c.claim}|${c.prediction}|${c.wouldChangeMind}'), dispute: d, mine: c,
              reload: reload)
          else if (c.hidden) Muted(c.submitted ? 'Submitted. You will see it once you submit yours.'
            : 'Not submitted yet.')
          else if (!c.submitted && slot != d.you) const Muted('Not submitted.')
          else ...[
            for (final (label, text) in [('Claim', c.claim), ('Prediction', c.prediction),
              (slot == d.you ? 'What would change my mind' : 'What would change their mind', c.wouldChangeMind)]) ...[
              Muted(label), Text(text)],
          ],
        ]),
    ]);
  }
}

class _MyClaim extends StatefulWidget {
  const _MyClaim({super.key, required this.dispute, required this.mine, required this.reload});

  final Dispute dispute;
  final Claim mine;
  final Future<void> Function() reload;

  @override
  State<_MyClaim> createState() => _MyClaimState();
}

class _MyClaimState extends State<_MyClaim> with Busy<_MyClaim> {
  late final _claim = TextEditingController(text: widget.mine.claim);
  late final _prediction = TextEditingController(text: widget.mine.prediction);
  late final _change = TextEditingController(text: widget.mine.wouldChangeMind);

  @override
  void dispose() {
    _claim.dispose();
    _prediction.dispose();
    _change.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final ok = await act(() => settleApi(context).claim(widget.dispute.id, claim: _claim.text.trim(),
      prediction: _prediction.text.trim(), wouldChangeMind: _change.text.trim()), doing: 'save your claim',
      done: 'Saved');
    if (ok) await widget.reload();
  }

  @override
  Widget build(BuildContext context) {
    final m = widget.mine;
    final all = [_claim, _prediction, _change];
    final changed = _claim.text.trim() != m.claim || _prediction.text.trim() != m.prediction
      || _change.text.trim() != m.wouldChangeMind;
    final signed = widget.dispute.proposed?.signedBy.isNotEmpty ?? false;
    void redraw(String _) => setState(() {});
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      field(_claim, 'What I claim', lines: 2, max: 3000, key: const Key('claim-claim'), onChanged: redraw),
      field(_prediction, 'What I predict the test will show', lines: 2, max: 3000, key: const Key('claim-prediction'),
        help: 'Be concrete: a number, a direction, a yes or no.', onChanged: redraw),
      field(_change, 'What would change my mind', lines: 2, max: 3000, key: const Key('claim-change'),
        help: 'The result you would accept as showing you were wrong.', onChanged: redraw),
      if (signed && changed) const Note('Saving a change clears the signatures on the proposed test.'),
      Buttons([FilledButton(
        onPressed: busy || !changed || all.any((c) => c.text.trim().isEmpty) ? null : _save,
        child: Text(m.submitted ? 'Save changes' : 'Submit my claim'))]),
    ]);
  }
}
