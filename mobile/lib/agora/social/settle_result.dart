/// The result: recording it, then each side acknowledges or contests it. No winner is declared.
library;

import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../widgets/parts.dart';
import 'api/settleit_api.dart';
import 'settle_list.dart';
import 'settle_test.dart';
import 'widgets.dart';

const _standing = {'waiting': 'Waiting for both sides to answer.',
  'acknowledged': 'Both sides acknowledge this result.', 'contested': 'This result is contested.',
  'no_answer': 'The time to answer has passed. Silence is not counted as agreement.'};

class ResultSection extends StatefulWidget {
  const ResultSection({super.key, required this.dispute, required this.reload});

  final Dispute dispute;
  final Future<void> Function() reload;

  @override
  State<ResultSection> createState() => _ResultSectionState();
}

class _ResultSectionState extends State<ResultSection> with Busy<ResultSection> {
  Future<void> _do(Future<void> Function() run) async {
    await act(run);
    await widget.reload();
  }

  @override
  Widget build(BuildContext context) {
    final d = widget.dispute, r = d.result!;
    final api = settleApi(context);
    bool has(String a) => d.actions.contains(a);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const Heading('Result'),
      Box(children: [
        Text(outcomeTitle(d, r.outcome), style: Theme.of(context).textTheme.titleSmall),
        Text(r.meaning),
        if (r.observations.isNotEmpty) ...[const Muted('What was seen'), ReadText(r.observations)],
        if (r.evidenceUrl.isNotEmpty) LinkText(r.evidenceUrl),
        Note('${_standing[r.standing] ?? r.standing}${r.standing == 'waiting' && r.answerBy != null
          ? ' Answer by ${dayText(r.answerBy)}.' : ''}'),
        for (final slot in const ['A', 'B'])
          if (r.answers[slot] case (final verdict, final reason))
            Text('${d.name(slot)} ${verdict == 'contested' ? 'contested' : 'acknowledged'} it'
              '${reason.isEmpty ? '.' : ': $reason'}'),
        for (final (slot, text) in d.responses) Text('${d.name(slot)}: $text'),
        Buttons([
          if (has('acknowledge')) FilledButton(
            onPressed: busy ? null : () => _do(() => api.answerResult(d.id, 'acknowledged')),
            child: const Text('Acknowledge the result')),
          if (has('contest')) OutlinedButton(onPressed: busy ? null : () async {
            final why = await askText(context, title: 'Contest the result', label: 'Why do you contest it?',
              action: 'Record my objection', max: 1000, min: 3);
            if (why != null) await _do(() => api.answerResult(d.id, 'contested', why));
          }, child: const Text('Contest it')),
          if (has('respond')) OutlinedButton(onPressed: busy ? null : () async {
            final text = await askText(context, title: 'Add a response', label: 'Your response', action: 'Post',
              body: 'You get one short response and it cannot be edited.', max: 1000, min: 1);
            if (text != null) await _do(() => api.addResponse(d.id, text));
          }, child: const Text('Add a response')),
        ]),
        if (has('publish') || has('unpublish')) ...[
          const Muted('A record is shown to signed-in members only if you both agree, under pen names or as Party A '
            'and Party B. What you each wrote is shown as written. Any change withdraws both agreements.'),
          Muted(d.consents >= 2 ? 'Published.' : d.consents == 1 ? 'One of you has agreed.' : 'Not published.'),
          Buttons([
            if (has('publish')) OutlinedButton(onPressed: () async {
              if (await confirmAndRun(context, title: 'Let other members read this record?', action: 'Agree',
                  run: () => api.publish(d.id, true))) {
                await widget.reload();
              }
            }, child: const Text('Agree to publish')),
            if (has('unpublish')) OutlinedButton(onPressed: busy ? null : () => _do(() => api.publish(d.id, false)),
              child: const Text('Take back my agreement')),
          ]),
        ],
        if (d.consents >= 2) Buttons([TextButton(onPressed: busy ? null : () async {
          final why = await askText(context, title: 'Report this record', label: 'What is wrong?',
            body: 'For example, it names someone. Moderators read what you write.', action: 'Send report',
            max: 500, min: 3);
          if (why != null) await act(() => api.report(d.id, why), doing: 'send the report', done: 'Report sent to moderators');
        }, child: const Text('Report this record'))]),
      ]),
    ]);
  }
}

class ResultFormScreen extends StatefulWidget {
  const ResultFormScreen({super.key, required this.dispute});

  final Dispute dispute;

  @override
  State<ResultFormScreen> createState() => _ResultFormScreenState();
}

class _ResultFormScreenState extends State<ResultFormScreen> {
  final _notes = TextEditingController(), _url = TextEditingController();
  String? _outcome;

  @override
  void dispose() {
    _notes.dispose();
    _url.dispose();
    super.dispose();
  }

  bool get _ready => _outcome != null && (_notes.text.trim().isNotEmpty || _url.text.trim().isNotEmpty);

  Future<void> _send() async {
    final api = settleApi(context);
    final ok = await confirmAndRun(context, title: 'Record this for good?', body: 'It cannot be edited.',
      action: 'Record it', run: () => api.submitResult(widget.dispute.id, outcome: _outcome!,
        observations: _notes.text.trim(), evidenceUrl: _url.text.trim()));
    if (ok && mounted) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    final d = widget.dispute;
    void redraw(String _) => setState(() {});
    return ModuleGate(feature: Feature.settleit, title: 'Record the result', child: Scaffold(
      appBar: AppBar(title: const Text('Record the result')),
      body: Body([
        const Heading('Which agreed result happened?'),
        RadioGroup<String>(groupValue: _outcome, onChanged: (v) => setState(() => _outcome = v),
          child: Column(children: [for (final e in (d.agreed?.outcomes ?? const <String, String>{}).entries)
            RadioListTile<String>(contentPadding: EdgeInsets.zero, value: e.key,
              title: Text(outcomeTitle(d, e.key)), subtitle: Text(e.value))])),
        field(_notes, 'What you saw', lines: 4, max: 10000, key: const Key('result-notes'), onChanged: redraw),
        field(_url, 'Link to the data (optional)', max: 500, keyboard: TextInputType.url, onChanged: redraw),
        const Muted('Give notes or a link. To record the fingerprint of a data file, use the Agora website.'),
        Buttons([FilledButton(onPressed: _ready ? _send : null, child: const Text('Record result'))]),
      ])));
  }
}
