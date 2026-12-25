import 'package:material_ui/material_ui.dart';

import '../widgets/loader.dart';
import 'ideamarket_api.dart';
import 'kit.dart';
import 'money_text.dart';

/// Scores of the teaser: what others gave, and the member's own.
class ScoresPart extends StatelessWidget {
  const ScoresPart(this.i, {super.key, required this.notes, required this.api, required this.reload});

  final Idea i;
  final List<IdeaScore> notes;
  final IdeaMarketApi api;
  final Future<void> Function() reload;

  static const _aspects = [('novelty', '1 = known, 5 = new to me'), ('specificity', '1 = vague, 5 = precise'),
    ('feasibility', '1 = unlikely, 5 = could be built now')];

  Future<void> _score(BuildContext context) async {
    final was = i.myScore;
    final v = {'novelty': was?.novelty ?? 0, 'specificity': was?.specificity ?? 0, 'feasibility': was?.feasibility ?? 0};
    var note = was?.note ?? '';
    final ok = await askFirst(context, title: 'Score this idea', yes: was == null ? 'Send score' : 'Update my score',
      ready: () => v.values.every((n) => n > 0), body: (_, set) => [
        const Text('Judge the teaser only: the full idea is sealed for you.'),
        for (final (k, help) in _aspects) Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(capital(k), style: const TextStyle(fontWeight: FontWeight.w700)), Quiet(help),
          Wrap(spacing: 4, children: [for (var n = 1; n <= 5; n++) ChoiceChip(
            label: Text('$n', semanticsLabel: '${capital(k)}: $n of 5'), selected: v[k] == n,
            onSelected: (_) => set(() => v[k] = n))]),
        ]),
        WordsField(label: 'Note for the originator (optional)', max: 1000, lines: 2, initial: note,
          onChanged: (t) => note = t, help: 'They read it without your name.'),
      ], run: () => api.score(i.id, novelty: v['novelty']!, specificity: v['specificity']!,
        feasibility: v['feasibility']!, note: note.trim()));
    if (!ok) return;
    if (context.mounted) showAgoraSnack(context, was == null ? 'Score sent.' : 'Score updated.');
    await reload();
  }

  @override
  Widget build(BuildContext context) {
    final n = i.scores.count, was = i.myScore;
    String shown(String k) => i.scores.of(k) == null ? '–' : '${i.scores.of(k)!.toStringAsFixed(1)} of 5';
    final said = [for (final s in notes) if (s.note.isNotEmpty) s];
    return MoneySection(title: 'Scores', glyph: 'star', children: [
      if (n == 0) const Text('Not scored yet.') else ...[
        for (final k in const ['overall', 'novelty', 'specificity', 'feasibility'])
          AmountLine(capital(k), shown(k), strong: k == 'overall'),
        Quiet('From $n member${n == 1 ? ' who works' : 's who work'} in one of the fields. They read the teaser only.'),
      ],
      if (said.isNotEmpty) const Text('What they wrote to you', style: TextStyle(fontWeight: FontWeight.w700)),
      for (final s in said) Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [QuoteText(s.note),
        Quiet('Novelty ${s.novelty}, specificity ${s.specificity}, feasibility ${s.feasibility}'
          '${s.current ? '' : '. About the earlier teaser'}')]),
      if (!i.mine) ...[
        if (was != null) Text(was.current ? 'Your score: novelty ${was.novelty}, specificity ${was.specificity}, '
          'feasibility ${was.feasibility}.' : 'The teaser has changed since you scored it, so your earlier score no longer '
          'counts.'),
        if (i.canScore) Buttons([
          OutlinedButton(onPressed: () => _score(context), child: Text(was == null ? 'Score this idea' : 'Score again')),
          if (was != null) TextButton(child: const Text('Remove my score'), onPressed: () async {
            if (await askFirst(context, title: 'Remove your score?', yes: 'Remove', danger: true,
              body: (_, _) => const [Text('Your score and your note are removed.')],
              run: () => api.removeScore(i.id))) {
              await reload();
            }
          }),
        ]) else Quiet('You cannot score this idea${i.scoreBlock.isEmpty ? '' : ': ${i.scoreBlock}'}.'),
      ],
    ]);
  }
}
