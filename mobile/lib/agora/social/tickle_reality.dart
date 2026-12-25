/// The reality meter: members' own 0-100 ratings and the links they cite and weigh.
library;

import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../widgets/parts.dart';
import 'api/tickles_api.dart';
import 'tickles_list.dart';
import 'widgets.dart';

class RealitySection extends StatefulWidget {
  const RealitySection({super.key, required this.tickle, required this.reload});

  final Tickle tickle;
  final Future<void> Function() reload;

  @override
  State<RealitySection> createState() => _RealitySectionState();
}

class _RealitySectionState extends State<RealitySection> with Busy<RealitySection> {
  late int _score = widget.tickle.myRating ?? 50;

  Future<void> _then(Future<void> Function() run, String doing, {String? done}) async {
    if (await act(run, doing: doing, done: done)) await widget.reload();
  }

  @override
  Widget build(BuildContext context) {
    final t = widget.tickle;
    final api = ticklesApi(context);
    final canAct = t.isMember && !t.archived;
    final median = t.median;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const Heading('How real is it?'),
      Text(median == null ? 'Nobody has rated this yet.'
        : 'Members say ${median.round()} out of 100 (middle of ${t.ratings} rating${t.ratings == 1 ? '' : 's'}).'),
      if (median != null) ExcludeSemantics(child: Padding(padding: const EdgeInsets.symmetric(vertical: 6),
        child: LinearProgressIndicator(value: median / 100, minHeight: 8))),
      const Muted("Members' own ratings and links. No AI judges this."),
      if (canAct) ...[
        Text('Your rating: $_score'),
        Slider(key: const Key('reality-slider'), value: _score.toDouble(), max: 100, divisions: 20,
          label: '$_score', semanticFormatterCallback: (v) => '${v.round()} out of 100',
          onChanged: (v) => setState(() => _score = v.round())),
        Buttons([OutlinedButton(onPressed: busy ? null
          : () => _then(() => api.rate(t.id, _score), 'save your rating', done: 'Rating saved'),
          child: const Text('Save rating'))]),
      ],
      const Heading('Evidence'),
      if (t.evidence.isEmpty) const Muted('No links yet.'),
      for (final e in t.evidence) Box(children: [
        Text(e.title, style: Theme.of(context).textTheme.titleSmall),
        Muted(e.direction == 'toward' ? 'Says it is getting closer' : 'Says it is not'),
        if (e.note.isNotEmpty) Text(e.note),
        LinkText(e.url),
        Muted('Holds up: ${e.holds} · Weak: ${e.weak}${e.myVerdict == null ? '' : ' · you said '
          '${e.myVerdict == 'holds' ? 'holds up' : 'weak'}'}'),
        Buttons([
          if (canAct) ...[
            for (final (v, label) in const [('holds', 'Holds up'), ('weak', 'Weak')])
              OutlinedButton(onPressed: busy ? null : () => _then(() => api.weigh(e.id, v), 'save that'),
                child: Text(label, semanticsLabel: '$label: ${e.title}')),
          ],
          TextButton(onPressed: busy ? null : () async {
            if (await confirmAndRun(context, title: 'Remove this link?', action: 'Remove', danger: true,
                run: () => api.dropEvidence(e.id))) {
              await widget.reload();
            }
          }, child: Text('Remove', semanticsLabel: 'Remove ${e.title}')),
          TextButton(onPressed: () => reportDialog(context, reasons: reportReasons,
            send: (r, d) => api.report('evidence', e.id, r, d)),
            child: Text('Report', semanticsLabel: 'Report ${e.title}')),
        ]),
      ]),
      if (canAct) Buttons([OutlinedButton(onPressed: () async {
        await push(context, EvidenceScreen(tickleId: t.id));
        await widget.reload();
      }, child: const Text('Add a link'))]),
    ]);
  }
}

class EvidenceScreen extends StatefulWidget {
  const EvidenceScreen({super.key, required this.tickleId});

  final String tickleId;

  @override
  State<EvidenceScreen> createState() => _EvidenceScreenState();
}

class _EvidenceScreenState extends State<EvidenceScreen> with Busy<EvidenceScreen> {
  final _url = TextEditingController(), _title = TextEditingController(), _note = TextEditingController();
  String _direction = 'toward';

  @override
  void dispose() {
    _url.dispose();
    _title.dispose();
    _note.dispose();
    super.dispose();
  }

  bool get _ready => _url.text.trim().length >= 8 && _title.text.trim().length >= 3;

  Future<void> _send() async {
    final ok = await act(() => ticklesApi(context).addEvidence(widget.tickleId, url: _url.text.trim(),
      title: _title.text.trim(), note: _note.text.trim(), direction: _direction), doing: 'add the link');
    if (ok && mounted) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) => ModuleGate(feature: Feature.tickles, title: 'Add a link', child: Scaffold(
    appBar: AppBar(title: const Text('Add a link')), body: Body([
    field(_url, 'Link (https://…)', max: 500, keyboard: TextInputType.url, onChanged: (_) => setState(() {})),
    field(_title, 'What it shows', max: 200, onChanged: (_) => setState(() {})),
    field(_note, 'Note (optional)', lines: 2, max: 1000),
    Choice<String>(label: 'What it suggests', value: _direction,
      options: const {'toward': 'It is getting closer', 'against': 'It is not'},
      onChanged: (v) => _direction = v ?? _direction),
    Buttons([FilledButton(onPressed: busy || !_ready ? null : _send, child: const Text('Add link'))]),
  ])));
}
