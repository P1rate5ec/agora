import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../services.dart';
import '../private/common.dart';
import 'client.dart';
import 'review.dart';

const _saveAfter = Duration(milliseconds: 800);

/// One handover: the questions, then the document.
class HandoverInterviewScreen extends StatelessWidget {
  const HandoverInterviewScreen({super.key, required this.id});

  final String id;

  @override
  Widget build(BuildContext context) {
    final ho = HandoverClient(AgoraScope.of(context).agora.http);
    return LoadedPage<Handover>(module: 'handover', title: 'Handover', load: () => ho.get(id),
      builder: (context, h, _) => [_Body(key: const ValueKey('body'), loaded: h, ho: ho)]);
  }
}

class _Body extends StatefulWidget {
  const _Body({super.key, required this.loaded, required this.ho});

  final Handover loaded;
  final HandoverClient ho;

  @override
  State<_Body> createState() => _BodyState();
}

class _BodyState extends State<_Body> with Busy {
  late Handover _h = widget.loaded;

  @override
  void didUpdateWidget(_Body old) {
    super.didUpdateWidget(old);
    if (old.loaded != widget.loaded) _h = widget.loaded;
  }

  void _set(Handover h) {
    if (mounted) setState(() => _h = h);
  }

  @override
  Widget build(BuildContext context) {
    final h = _h;
    final current = h.current;
    final open = current == null || current >= h.turns.length ? null : h.turns[current];
    final done = h.turns.where((t) => t.answer != null).toList();
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Semantics(header: true, child: Text(h.title, style: Theme.of(context).textTheme.titleLarge)),
      Section(title: 'Questions', children: [
        LinearProgressIndicator(value: h.total == 0 ? 0 : (h.answered / h.total).clamp(0, 1),
          semanticsLabel: 'Questions answered'),
        const SizedBox(height: 4),
        Hint('${h.answered} of ${h.total} answered'),
        if (!h.discarded) ...[
          if (h.aiAvailable) ...[
            SwitchListTile(contentPadding: EdgeInsets.zero, value: h.aiAllowed,
              title: const Text('Let AI ask follow-up questions and write the draft'),
              subtitle: Text(h.aiAllowed ? 'Your answers for this handover are sent to the AI. Turn this off at any time.'
                : 'Off: nothing you write here is sent to any AI.'),
              onChanged: busy ? null : (on) => run(() async => _set(await widget.ho.setAi(h.id, on)))),
          ] else Para('${h.aiReason} Your draft is built from your own answers.'.trim()),
          Problem(problem),
        ],
        if (open != null) _Question(key: ValueKey('${open.n}:${open.question}'), h: h, turn: open, ho: widget.ho,
          onChange: _set)
        else if (!h.discarded) const Para('You have been through every question. Make the draft below when you are ready.'),
        if (done.isNotEmpty) More(title: 'Your answers (${done.length})', children: [
          for (final t in done) _Answered(key: ValueKey('a${t.n}'), h: h, turn: t, ho: widget.ho, onChange: _set),
        ]),
      ]),
      HandoverReview(h: h, ho: widget.ho, onChange: _set),
    ]);
  }
}

/// The open question, with the half-typed answer kept on the server.
class _Question extends StatefulWidget {
  const _Question({super.key, required this.h, required this.turn, required this.ho, required this.onChange});

  final Handover h;
  final Turn turn;
  final HandoverClient ho;
  final void Function(Handover) onChange;

  @override
  State<_Question> createState() => _QuestionState();
}

class _QuestionState extends State<_Question> with Busy {
  late final _text = TextEditingController(text: widget.h.savedAnswer);
  late final AppLifecycleListener _lifecycle;
  Timer? _timer;
  String? _pending;
  String _saved = '';

  @override
  void initState() {
    super.initState();
    _lifecycle = AppLifecycleListener(onInactive: _flush);
  }

  @override
  void dispose() {
    _flush(); // Leaving the screen keeps what was typed.
    _lifecycle.dispose();
    _text.dispose();
    super.dispose();
  }

  void _typed(String value) {
    setState(() {});
    _pending = value;
    _timer?.cancel();
    _timer = Timer(_saveAfter, _flush);
  }

  void _flush() {
    _timer?.cancel();
    final value = _pending;
    _pending = null;
    if (value == null) return;
    unawaited(_save(value));
  }

  Future<void> _save(String value) async {
    void say(String s) {
      if (mounted && context.mounted) setState(() => _saved = s);
    }
    try {
      await widget.ho.save(widget.h.id, widget.turn.n, value);
      say('Saved. You can leave and carry on later.');
    } catch (e) {
      say('Not saved: ${serverWords(e)}');
    }
  }

  Future<void> _submit(Future<Handover> Function() call) async {
    final unsaved = _pending;
    _timer?.cancel();
    _pending = null;
    Handover? next;
    final done = await run(() async => next = await call());
    if (done) {
      widget.onChange(next!);
    } else if (unsaved != null && mounted) {
      _typed(unsaved); // The answer was refused: keep trying to save the words.
    }
  }

  @override
  Widget build(BuildContext context) {
    final h = widget.h;
    final t = widget.turn;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Hint(t.followUp ? 'Follow-up question' : 'Question ${h.answered + 1} of ${h.total}'),
      Text(t.question, style: Theme.of(context).textTheme.titleMedium),
      const SizedBox(height: 8),
      PrivateField(controller: _text, label: 'Your answer', lines: 5, max: 5000, onChanged: _typed),
      Buttons([
        FilledButton(onPressed: busy || _text.text.trim().isEmpty ? null
          : () => _submit(() => widget.ho.answer(h.id, t.n, _text.text.trim())),
          child: Text(busy ? 'Saving…' : 'Save and continue')),
        TextButton(onPressed: busy ? null : () => _submit(() => widget.ho.skip(h.id, t.n)), child: const Text('Skip')),
      ]),
      Problem(problem),
      // Below the buttons: text appearing above them would move them from under the finger.
      Semantics(liveRegion: true, child: Hint(_saved)),
    ]);
  }
}

class _Answered extends StatefulWidget {
  const _Answered({super.key, required this.h, required this.turn, required this.ho, required this.onChange});

  final Handover h;
  final Turn turn;
  final HandoverClient ho;
  final void Function(Handover) onChange;

  @override
  State<_Answered> createState() => _AnsweredState();
}

class _AnsweredState extends State<_Answered> with Busy {
  final _text = TextEditingController();
  bool _editing = false;

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    Handover? next;
    if (!await run(() async => next = await widget.ho.editAnswer(widget.h.id, widget.turn.n, _text.text))) return;
    if (!mounted) return;
    setState(() => _editing = false);
    widget.onChange(next!);
  }

  @override
  Widget build(BuildContext context) {
    final t = widget.turn;
    return Padding(padding: const EdgeInsets.only(bottom: 16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(t.question, style: const TextStyle(fontWeight: FontWeight.bold)),
        const SizedBox(height: 4),
        if (_editing) ...[
          PrivateField(controller: _text, label: 'Your answer', lines: 3, max: 5000),
          Buttons([
            FilledButton(onPressed: busy ? null : _save, child: const Text('Save')),
            TextButton(onPressed: () => setState(() => _editing = false), child: const Text('Cancel')),
          ]),
          Problem(problem),
        ] else ...[
          Text((t.answer?.isEmpty ?? true) ? 'Skipped' : t.answer!),
          if (!widget.h.discarded) Buttons([TextButton(
            onPressed: () => setState(() { _text.text = t.answer ?? ''; _editing = true; }),
            child: Text('Change', semanticsLabel: 'Change answer: ${t.question}'))]),
        ],
      ]));
  }
}
