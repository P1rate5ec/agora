import 'package:material_ui/material_ui.dart';

import '../../widgets/parts.dart';
import '../private/common.dart';
import 'client.dart';
import 'words.dart';

/// Check the finished model, then accept it or ask for changes. Only group admins decide.
class DecideSection extends StatefulWidget {
  const DecideSection({super.key, required this.e, required this.ft, required this.reload});

  final Engagement e;
  final FtLabsClient ft;
  final Future<void> Function() reload;

  @override
  State<DecideSection> createState() => _DecideSectionState();
}

class _DecideSectionState extends State<DecideSection> {
  final _note = TextEditingController(), _missing = TextEditingController();
  late String _picked = widget.e.finished.last.id;
  bool _asking = false;

  @override
  void dispose() {
    _note.dispose();
    _missing.dispose();
    super.dispose();
  }

  Future<void> _accept(TrainingRun r) async {
    final e = widget.e;
    final done = await confirmAndRun(context, title: 'Accept the model?',
      body: e.dealId != null ? 'The payment deal is told that it passed.' : 'Accept this model for your group.',
      action: 'Accept', problem: serverWords,
      run: () => widget.ft.accept(e.id, jobId: r.id, weightsSha256: r.weightsSha256, note: _note.text.trim()));
    if (done) await widget.reload();
  }

  Future<void> _changes() async {
    final done = await confirmAndRun(context, title: 'Ask for changes?', body: _missing.text.trim(), action: 'Send',
      problem: serverWords, run: () => widget.ft.requestChanges(widget.e.id, _missing.text.trim()));
    if (done) await widget.reload();
  }

  @override
  Widget build(BuildContext context) {
    final e = widget.e;
    final runs = e.finished;
    final r = runs.firstWhere((x) => x.id == _picked, orElse: () => runs.last);
    final ready = e.readyToAccept.contains(r.id);
    final noteOk = e.examMode || _note.text.trim().length >= 10;
    final scores = e.evals.where((v) => v.jobId == r.id).toList();
    return Section(title: 'Check the model', children: [
      if (r.practice) const Para('Practice mode: there is no real model, but you can try every step.'),
      if (runs.length > 1) RadioGroup<String>(groupValue: r.id, onChanged: (v) => setState(() => _picked = v ?? _picked),
        child: Column(children: [
          for (final x in runs) RadioListTile<String>(contentPadding: EdgeInsets.zero, value: x.id,
            title: Text('From run ${e.runs.indexOf(x) + 1}')),
        ])),
      if (e.examMode) ...[
        Para('The model has to score ${percent(e.threshold)} or more on the agreed exam.'),
        for (final v in scores) Para('Exam result: ${percent(v.score)}, ${v.passed ? 'passed' : 'not passed'}.'),
        if (!ready) const Hint('You can accept the model once it has passed the exam. Exam runs are added on the website.'),
      ] else if (e.can.decide) PrivateField(controller: _note, label: 'How did your group check it?', lines: 3,
          max: 2000, help: 'One sentence is enough. It is kept with the project.', onChanged: (_) => setState(() {}))
      else const Para('A group admin tries the model and decides.'),
      if (e.can.decide) ...[
        Buttons([
          FilledButton(onPressed: ready && noteOk ? () => _accept(r) : null, child: const Text('Accept the model')),
          OutlinedButton(onPressed: () => setState(() => _asking = !_asking), child: const Text('Ask for changes')),
        ]),
        if (_asking) ...[
          const SizedBox(height: 12),
          PrivateField(controller: _missing, label: 'What is missing?', lines: 3, max: 2000,
            onChanged: (_) => setState(() {})),
          Buttons([FilledButton(onPressed: _missing.text.trim().isEmpty ? null : _changes,
            child: const Text('Send'))]),
        ],
      ],
    ]);
  }
}
