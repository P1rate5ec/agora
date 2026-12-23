import 'package:material_ui/material_ui.dart';

import '../api/matching.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/parts.dart';

const matchQuestionsTitle = 'Help us find the right people';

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

/// The matching questions (`/v1/matching/answers`), in the web's words: what the member offers, what they look for and
/// how much each wish matters, and how far from their field to look. Every answer has its own choice of who it is for.
/// Nothing is sent until Save, which closes the screen with what the server saved.
class MatchQuestionsScreen extends StatefulWidget {
  const MatchQuestionsScreen({super.key, required this.answers});

  final MatchAnswers answers;

  @override
  State<MatchQuestionsScreen> createState() => _MatchQuestionsScreenState();
}

class _MatchQuestionsScreenState extends State<MatchQuestionsScreen> {
  late final _offers = TextEditingController(text: widget.answers.offers.join('\n'));
  late final _wants = TextEditingController(text: widget.answers.wants.join('\n'));
  late final Map<String, String> _levels = {
    for (final e in widget.answers.levels.entries)
      e.key: answerLevels.containsKey(e.value) ? e.value : 'matching'};

  /// Wish in lower case to how much it matters; a wish that comes back keeps what was chosen for it.
  late final Map<String, String> _matters = {
    for (final e in widget.answers.importance.entries) e.key.toLowerCase(): e.value};
  late int _far = widget.answers.distance;
  bool _dirty = false;
  bool _busy = false;
  String? _problem;

  bool _asks(String question) => widget.answers.levels.containsKey(question);

  String _mattersFor(String wish) => switch (_matters[wish.toLowerCase()]) {
    final v? when _importance.containsKey(v) => v,
    _ => 'normal',
  };

  @override
  void dispose() {
    _offers.dispose();
    _wants.dispose();
    super.dispose();
  }

  void _change(VoidCallback what) => setState(() { what(); _dirty = true; });

  Future<void> _save() async {
    setState(() { _busy = true; _problem = null; });
    final wants = answerLines(_wants.text);
    try {
      final saved = await AgoraScope.of(context).agora.matching.saveAnswers(
        offers: answerLines(_offers.text), wants: wants, levels: _levels,
        importance: _asks('importance') ? {for (final w in wants) w: _mattersFor(w)} : null,
        distance: _asks('distance') ? _far : null);
      if (!mounted) return;
      _dirty = false;
      Navigator.of(context).pop(saved);
    } catch (e) {
      if (mounted) setState(() { _busy = false; _problem = 'Could not save your answers. ${friendlyError(e)}'; });
    }
  }

  Future<void> _leave() async {
    final nav = Navigator.of(context);
    final leave = await confirmAndRun(context, title: 'Leave without saving?',
      body: 'What you changed here is not saved yet.', action: 'Leave', cancel: 'Stay', run: () async {});
    if (leave && mounted) nav.pop();
  }

  Widget _level(String question, String about) => Padding(padding: const EdgeInsets.only(top: 16),
    child: DropdownButtonFormField<String>(key: Key('mq-$question-level'), initialValue: _levels[question],
      isExpanded: true, decoration: InputDecoration(label: Text('Who is this for?', semanticsLabel: 'Who is this for? ($about)')),
      items: [for (final e in answerLevels.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
      onChanged: _busy ? null : (v) => _change(() => _levels[question] = v ?? 'matching')));

  List<Widget> _list(String question, TextEditingController text, String title, String hint) {
    final max = widget.answers.maxItems, length = widget.answers.maxLength;
    final lines = answerLines(text.text);
    return [
      _Heading(title),
      TextField(key: Key('mq-$question'), controller: text, minLines: 3, maxLines: null, enabled: !_busy,
        onChanged: (_) => _change(() {}),
        decoration: InputDecoration(border: const OutlineInputBorder(), helperText: '$hint One per line, up to $max.',
          helperMaxLines: 4)),
      if (lines.length > max) ProblemText('Only the first $max are kept.'),
      if (lines.any((l) => l.length > length)) ProblemText('Only the first $length letters of a line are kept.'),
      _level(question, title),
    ];
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final wishes = answerLines(_wants.text).take(widget.answers.maxItems);
    const important = 'How much does each one matter?';
    const far = 'How far from your own field should we look?';
    return PopScope(canPop: !_dirty && !_busy, onPopInvokedWithResult: (popped, _) {
      if (!popped && !_busy) _leave();
    }, child: Scaffold(
      appBar: AppBar(title: const Text('Better matches')),
      body: SafeArea(child: ListView(padding: const EdgeInsets.fromLTRB(16, 16, 16, 32), children: [
        Text(matchQuestionsTitle, style: theme.textTheme.titleLarge),
        const HelpText('Optional questions. You choose, for each one, whether anybody can see your answer. An answer '
          'used for matching only is never shown, but it can be the reason someone appears in your suggestions or you '
          'in theirs.', padding: EdgeInsets.only(top: 8)),
        if (_asks('offers')) ..._list('offers', _offers, 'What could you help someone with?',
          'A method, an instrument, a data set, a skill.'),
        if (_asks('wants')) ..._list('wants', _wants, 'What are you looking for?', 'The same kinds of thing.'),
        if (_asks('importance') && wishes.isNotEmpty) ...[
          const _Heading(important),
          for (final w in wishes) Semantics(container: true, label: 'How much does this matter: $w',
            child: Padding(padding: const EdgeInsets.only(bottom: 8),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                ExcludeSemantics(child: Text(w)),
                Wrap(spacing: 8, children: [for (final e in _importance.entries) ChoiceChip(
                  key: Key('mq-matters-${w.toLowerCase()}-${e.key}'), label: Text(e.value),
                  selected: _mattersFor(w) == e.key,
                  onSelected: _busy ? null : (_) => _change(() => _matters[w.toLowerCase()] = e.key))]),
              ]))),
          _level('importance', important),
        ],
        if (_asks('distance')) ...[
          const _Heading(far),
          Slider(key: const Key('mq-distance'), min: 1, max: 5, divisions: 4, value: _far.toDouble(),
            semanticFormatterCallback: (v) => _distance[v.round()],
            onChanged: _busy ? null : (v) => _change(() => _far = v.round())),
          ExcludeSemantics(child: Row(mainAxisAlignment: MainAxisAlignment.spaceBetween, children: [
            for (final end in const ['My field', 'Far away']) Flexible(child: Text(end, style: theme.textTheme.bodySmall))])),
          ExcludeSemantics(child: Text(_distance[_far], style: theme.textTheme.titleSmall)),
          const HelpText('This changes your own suggestions only.', padding: EdgeInsets.only(top: 4)),
          _level('distance', far),
        ],
        const SizedBox(height: 24),
        if (_problem != null) Padding(padding: const EdgeInsets.only(bottom: 12), child: ProblemText(_problem!)),
        FilledButton(key: const Key('mq-save'), onPressed: _busy ? null : _save,
          child: Text(_busy ? 'Saving' : 'Save answers')),
      ]))));
  }
}

class _Heading extends StatelessWidget {
  const _Heading(this.text);

  final String text;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.only(top: 28, bottom: 8),
    child: Semantics(header: true, child: Text(text, style: Theme.of(context).textTheme.titleMedium)));
}
