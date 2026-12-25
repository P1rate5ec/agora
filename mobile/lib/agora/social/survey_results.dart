/// Totals only, as the server releases them. Hidden small cells show its word for them.
library;

import 'package:material_ui/material_ui.dart';

import 'api/surveys_api.dart';
import 'widgets.dart';

/// One option with its bar. Read out as one sentence.
class ResultBar extends StatelessWidget {
  const ResultBar({super.key, required this.option, required this.count, required this.label, required this.total});

  final String option, label;
  final int? count;
  final int total;

  @override
  Widget build(BuildContext context) {
    final n = count;
    final share = n == null || total == 0 ? 0.0 : (n / total).clamp(0.0, 1.0);
    final shown = n == null ? label : '$n (${(share * 100).round()}%)';
    return Semantics(label: '$option: ${n == null ? label : '$n of $total, ${(share * 100).round()} percent'}',
      container: true, child: ExcludeSemantics(child: Padding(padding: const EdgeInsets.symmetric(vertical: 4),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text('$option: $shown'),
          const SizedBox(height: 4),
          LinearProgressIndicator(value: share, minHeight: 10, borderRadius: BorderRadius.circular(5)),
        ]))));
  }
}

class ResultsBody extends StatelessWidget {
  const ResultsBody({super.key, required this.results});

  final Results results;

  @override
  Widget build(BuildContext context) {
    final r = results;
    if (!r.released) return Note(r.message);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Muted('Totals from ${r.responses} answers. Options chosen by one or two people are hidden. Nobody, including '
        'you, can see who answered what.'),
      if (r.leftOut) const Note('Some answers are left out: someone withdrew, so the small group they were counted '
        'in is hidden to protect them.'),
      for (final q in r.questions) Box(children: [
        Text(q.text, style: Theme.of(context).textTheme.titleSmall),
        Muted('${q.answered} answered'),
        for (final (option, count, label) in q.cells)
          ResultBar(option: option, count: count, label: label, total: r.responses),
        if (q.mean != null) Text('Mean ${q.mean} · median ${q.median}'),
        if (q.q1 != null && q.q3 != null) Muted('Middle half: ${q.q1} to ${q.q3}'),
        if (q.type == 'number' && q.mean == null) const Muted('Too few answers to summarise safely'),
        if (q.type == 'text') ...[
          if (q.texts.isEmpty) Muted(q.withheld ? 'Written answers are held back until at least 5 people have written '
            'one.' : 'No written answers.'),
          for (final t in q.texts) Note(t),
        ],
      ]),
    ]);
  }
}
