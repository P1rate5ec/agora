import 'package:material_ui/material_ui.dart';

import '../api/matching.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/match_answers.dart';
import '../widgets/parts.dart';

export '../widgets/match_answers.dart' show answerLevels, answerLines;

const matchQuestionsTitle = 'Help us find the right people';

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
  late final _draft = MatchDraft(widget.answers)..addListener(() { if (mounted) setState(() {}); });
  bool _busy = false;
  String? _problem;

  @override
  void dispose() {
    _draft.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    setState(() { _busy = true; _problem = null; });
    try {
      final saved = await _draft.save(AgoraScope.of(context).agora.matching);
      if (mounted) Navigator.of(context).pop(saved);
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

  @override
  Widget build(BuildContext context) => PopScope(canPop: !_draft.dirty && !_busy, onPopInvokedWithResult: (popped, _) {
    if (!popped && !_busy) _leave();
  }, child: Scaffold(
    appBar: AppBar(title: const Text('Better matches')),
    body: SafeArea(child: ListView(padding: const EdgeInsets.fromLTRB(16, 16, 16, 32), children: [
      Text(matchQuestionsTitle, style: Theme.of(context).textTheme.titleLarge),
      MatchAnswersFields(draft: _draft, busy: _busy),
      const SizedBox(height: 24),
      if (_problem != null) Padding(padding: const EdgeInsets.only(bottom: 12), child: ProblemText(_problem!)),
      FilledButton(key: const Key('mq-save'), onPressed: _busy ? null : _save,
        child: Text(_busy ? 'Saving' : 'Save answers')),
    ]))));
}
