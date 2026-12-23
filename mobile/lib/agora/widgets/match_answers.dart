import 'package:material_ui/material_ui.dart';

import '../api/matching.dart';
import 'parts.dart';

/// Who an answer is for. `matching` is the default: nobody sees an answer unless the member says so.
const answerLevels = {
  'matching': 'Matching only, never shown',
  'shown': 'Also shown on my match cards',
  'off': 'Keep, but do not use',
};

const _importance = {'low': 'A little', 'normal': 'Some', 'high': 'A lot'};

const _distance = ['', 'Stay in my own field', 'Mostly close to my field', 'No preference',
  'Some people from other fields', 'As far from my field as possible'];

/// One answer per line: trimmed, no blanks, no repeats.
List<String> answerLines(String text) {
  final seen = <String>{};
  return [for (final l in text.split('\n').map((l) => l.trim().replaceAll(RegExp(r'\s+'), ' ')))
    if (l.isNotEmpty && seen.add(l.toLowerCase())) l];
}

/// The answers while they are being written: on their own screen and in onboarding. Nothing is sent before [save].
class MatchDraft extends ChangeNotifier {
  MatchDraft(this.answers) {
    _take(answers);
  }

  /// What the server has, and which questions it asks.
  MatchAnswers answers;
  final offers = TextEditingController();
  final wants = TextEditingController();
  late Map<String, String> levels;

  /// Wish in lower case to how much it matters; a wish that comes back keeps what was chosen for it.
  late Map<String, String> _matters;
  late int distance;
  bool _dirty = false, _disposed = false;

  bool get dirty => _dirty;

  void _take(MatchAnswers a) {
    answers = a;
    offers.text = a.offers.join('\n');
    wants.text = a.wants.join('\n');
    levels = {for (final e in a.levels.entries) e.key: answerLevels.containsKey(e.value) ? e.value : 'matching'};
    _matters = {for (final e in a.importance.entries) e.key.toLowerCase(): e.value};
    distance = a.distance;
    _dirty = false;
  }

  bool asks(String question) => answers.levels.containsKey(question);

  String mattersFor(String wish) => switch (_matters[wish.toLowerCase()]) {
    final v? when _importance.containsKey(v) => v,
    _ => 'normal',
  };

  void change([VoidCallback? what]) {
    what?.call();
    _dirty = true;
    notifyListeners();
  }

  /// Sends every answer the server asks for, and keeps what it answered.
  Future<MatchAnswers> save(MatchingClient api) async {
    final wishes = answerLines(wants.text);
    final saved = await api.saveAnswers(offers: answerLines(offers.text), wants: wishes, levels: levels,
      importance: asks('importance') ? {for (final w in wishes) w: mattersFor(w)} : null,
      distance: asks('distance') ? distance : null);
    if (_disposed) return saved;
    _take(saved);
    notifyListeners();
    return saved;
  }

  @override
  void dispose() {
    _disposed = true;
    offers.dispose();
    wants.dispose();
    super.dispose();
  }
}

/// The questions themselves, in the web's words (web: components/MatchAnswersFields.tsx).
class MatchAnswersFields extends StatelessWidget {
  const MatchAnswersFields({super.key, required this.draft, this.busy = false});

  final MatchDraft draft;
  final bool busy;

  Widget _level(String question, String about) => Padding(padding: const EdgeInsets.only(top: 16),
    child: DropdownButtonFormField<String>(key: Key('mq-$question-level'), initialValue: draft.levels[question],
      isExpanded: true, decoration: InputDecoration(label: Text('Who is this for?', semanticsLabel: 'Who is this for? ($about)')),
      items: [for (final e in answerLevels.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
      onChanged: busy ? null : (v) => draft.change(() => draft.levels[question] = v ?? 'matching')));

  List<Widget> _list(String question, TextEditingController text, String title, String hint) {
    final max = draft.answers.maxItems, length = draft.answers.maxLength;
    final lines = answerLines(text.text);
    return [
      _Heading(title),
      TextField(key: Key('mq-$question'), controller: text, minLines: 3, maxLines: null, enabled: !busy,
        onChanged: (_) => draft.change(),
        decoration: InputDecoration(border: const OutlineInputBorder(), helperText: '$hint One per line, up to $max.',
          helperMaxLines: 4)),
      if (lines.length > max) ProblemText('Only the first $max are kept.'),
      if (lines.any((l) => l.length > length)) ProblemText('Only the first $length letters of a line are kept.'),
      _level(question, title),
    ];
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(listenable: draft, builder: (context, _) {
    final theme = Theme.of(context);
    final wishes = answerLines(draft.wants.text).take(draft.answers.maxItems);
    const important = 'How much does each one matter?';
    const far = 'How far from your own field should we look?';
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const HelpText('Optional questions. You choose, for each one, whether anybody can see your answer. An answer '
        'used for matching only is never shown, but it can be the reason someone appears in your suggestions or you '
        'in theirs.', padding: EdgeInsets.only(top: 8)),
      if (draft.asks('offers')) ..._list('offers', draft.offers, 'What could you help someone with?',
        'A method, an instrument, a data set, a skill.'),
      if (draft.asks('wants')) ..._list('wants', draft.wants, 'What are you looking for?', 'The same kinds of thing.'),
      if (draft.asks('importance') && wishes.isNotEmpty) ...[
        const _Heading(important),
        for (final w in wishes) Semantics(container: true, label: 'How much does this matter: $w',
          child: Padding(padding: const EdgeInsets.only(bottom: 8),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              ExcludeSemantics(child: Text(w)),
              Wrap(spacing: 8, children: [for (final e in _importance.entries) ChoiceChip(
                key: Key('mq-matters-${w.toLowerCase()}-${e.key}'), label: Text(e.value),
                selected: draft.mattersFor(w) == e.key,
                onSelected: busy ? null : (_) => draft.change(() => draft._matters[w.toLowerCase()] = e.key))]),
            ]))),
        _level('importance', important),
      ],
      if (draft.asks('distance')) ...[
        const _Heading(far),
        Slider(key: const Key('mq-distance'), min: 1, max: 5, divisions: 4, value: draft.distance.toDouble(),
          semanticFormatterCallback: (v) => _distance[v.round()],
          onChanged: busy ? null : (v) => draft.change(() => draft.distance = v.round())),
        ExcludeSemantics(child: Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
          for (final end in const ['My field', 'Far away']) Flexible(child: Text(end, style: theme.textTheme.bodySmall))])),
        ExcludeSemantics(child: Text(_distance[draft.distance], style: theme.textTheme.titleSmall)),
        const HelpText('This changes your own suggestions only.', padding: EdgeInsets.only(top: 4)),
        _level('distance', far),
      ],
    ]);
  });
}

class _Heading extends StatelessWidget {
  const _Heading(this.text);

  final String text;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.only(top: 28, bottom: 8),
    child: Semantics(header: true, child: Text(text, style: Theme.of(context).textTheme.titleMedium)));
}
