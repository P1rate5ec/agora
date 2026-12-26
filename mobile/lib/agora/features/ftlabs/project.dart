import 'package:material_ui/material_ui.dart';

import '../../services.dart';
import '../../widgets/parts.dart';
import '../../widgets/report_content.dart';
import '../private/common.dart';
import 'client.dart';
import 'decide.dart';
import 'words.dart';

/// One project with a lab: where it stands, the plan to agree to, the model to accept, and what happened.
class FtProjectScreen extends StatelessWidget {
  const FtProjectScreen({super.key, required this.id});

  final String id;

  @override
  Widget build(BuildContext context) {
    final ft = FtLabsClient(AgoraScope.of(context).agora.http);
    return LoadedPage<Engagement>(module: 'ftlabs', title: 'Fine-tuning project', load: () => ft.get(id),
      builder: (context, e, reload) => [
        Semantics(header: true, child: Text(e.labName, style: Theme.of(context).textTheme.titleLarge)),
        Para('For ${e.groupName} · ${statusWords(e.status)}'),
        Section(title: 'Where it stands', children: [
          if (stepWords(e) case final s?) Hint(s),
          Para(nextStep(e)),
          if (e.endReason.isNotEmpty) Para('“${e.endReason}”'),
          More(title: 'What ${e.groupName} asked for', children: [
            Text(e.goal),
            Hint([e.requestedBy, if (e.team.isNotEmpty) 'worked on by ${e.team.join(', ')}'].join(' · ')),
          ]),
          OutlinedButton(onPressed: reload, child: const Text('Check again')),
        ]),
        if (e.acceptedBy != null) Section(title: 'Hand-over', children: [
          Para('${e.acceptedBy} accepted the model on ${dayWords(e.acceptedAt)}${e.examMode ? '' : ' after the group’s own check'}.'),
          if (e.acceptedNote.isNotEmpty) Para('“${e.acceptedNote}”'),
          if (e.handedOverAt != null) Para('Handed over on ${dayWords(e.handedOverAt)}.'),
          const Hint('The model files are downloaded on the website.'),
        ]),
        if (e.status == 'trained' && e.finished.isNotEmpty) DecideSection(
          key: ValueKey('decide ${e.finished.length}'), e: e, ft: ft, reload: reload),
        if (e.runs.isNotEmpty) Section(title: 'Training', children: [
          for (final (i, r) in e.runs.indexed) ...[
            Wrap(spacing: 8, runSpacing: 4, children: [
              Text('Run ${i + 1}', style: const TextStyle(fontWeight: FontWeight.bold)),
              if (r.practice) const Tag('Practice'),
              Tag(r.stopping ? 'Stopping' : runWords(r.status))]),
            if (r.status == 'running') ...[
              LinearProgressIndicator(value: (r.progress / 100).clamp(0, 1), semanticsLabel: 'Run ${i + 1}'),
              Hint('${r.progress.round()}% done'),
            ],
            if (r.failure.isNotEmpty) Para(r.failure),
            if (r.status == 'succeeded') Para(r.practice
              ? 'This was a practice run: the numbers are made up and there is no real model.' : resultLine(r)),
          ],
        ]),
        if (e.terms case final t?) Section(title: 'Plan', children: [
          Align(alignment: AlignmentDirectional.centerStart, child: Tag(
            '${t.agreed ? 'Agreed' : 'Waiting for the group'}${t.version > 1 ? ' · version ${t.version}' : ''}')),
          Hint('${t.proposedBy} proposed it${t.agreed && e.agreedBy.isNotEmpty ? ', ${e.agreedBy} agreed' : ''}.'),
          if (t.note.isNotEmpty) Para(t.note),
          Para('Starting model: ${e.modelLabel ?? 'chosen by the lab'}${e.modelLicence == null ? '' : ' (licence: ${e.modelLicence})'}'),
          Para('Trained: ${placeWords(t.location)}'),
          Para(t.examMode
            ? 'Check: it must score ${percent(t.threshold)} or more on your exam (${t.questions} questions).'
            : 'Check: your group tries the model and decides. No exam.'),
          Para('Price: ${_price(t)}'),
          for (final m in e.milestones) Para(
            '${m.done ? 'Done' : 'To do'}: ${m.title}${m.due == null ? '' : ' (by ${dayWords(m.due)})'}'),
          if (e.can.agree) Buttons([FilledButton(onPressed: () async {
            final done = await confirmAndRun(context, title: 'Agree to this plan?',
              body: t.priceMinor > 0 ? 'Agree for ${e.groupName}. This opens a payment deal of ${_price(t)}.'
                : 'Agree for ${e.groupName}.',
              action: 'Agree', run: () => ft.agree(e.id, t.sha256), problem: serverWords);
            // A plan that changed meanwhile is refused; show the new one.
            await reload();
            if (done && context.mounted) {
              ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Plan agreed')));
            }
          }, child: const Text('Agree to this plan'))]),
          if (e.status == 'scoped' && e.can.isGroupAdmin && !e.can.agree)
            const Hint('You proposed this paid plan yourself, so another group admin has to agree to it.'),
        ]),
        Section(title: 'History', children: [
          for (final h in e.history.reversed) Padding(padding: const EdgeInsets.only(bottom: 8),
            child: Text('${dayWords(h.at)}: ${historyWords(h.kind)}${h.note.isEmpty ? '' : ': ${h.note}'}${h.by.isEmpty ? '' : ' · ${h.by}'}')),
        ]),
        // Ending with a reason for the group is the lab's job, on the website.
        if (e.can.end && !(e.can.isStaff && !e.can.isGroupAdmin)) _End(e: e, ft: ft, reload: reload),
        ReportContent('ftlabs:engagement', e.id, 'the request and the plan'),
        const Hint('Plans, data files, notes and training are handled on the website.'),
      ]);
  }
}

String _price(Terms t) => t.priceMinor == 0 ? 'Free' : '${t.currency} ${(t.priceMinor / 100).toStringAsFixed(2)}';

class _End extends StatelessWidget {
  const _End({required this.e, required this.ft, required this.reload});

  final Engagement e;
  final FtLabsClient ft;
  final Future<void> Function() reload;

  @override
  Widget build(BuildContext context) {
    final early = e.status == 'requested' || e.status == 'scoped';
    return Buttons([TextButton(onPressed: () async {
      final done = await confirmAndRun(context,
        title: early ? 'Take the request back?' : 'End this project?',
        body: 'Training stops, and the data files and models are removed from Agora’s computers.',
        action: early ? 'Take it back' : 'End it', danger: true, run: () => ft.end(e.id, ''), problem: serverWords);
      if (done) await reload();
    }, child: Text(early ? 'Take the request back' : 'End this project'))]);
  }
}
