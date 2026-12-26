import 'package:material_ui/material_ui.dart';

import '../../services.dart';
import '../../widgets/parts.dart';
import '../../widgets/report_content.dart';
import '../private/common.dart';
import 'add.dart';
import 'client.dart';
import 'export.dart';

/// One record: confirm my part, what people did, how AI was used, seal, share.
class HumanRecordScreen extends StatelessWidget {
  const HumanRecordScreen({super.key, required this.id});

  final String id;

  @override
  Widget build(BuildContext context) {
    final hh = HumanHandClient(AgoraScope.of(context).agora.http);
    return LoadedPage<HumanRecord>(module: 'humanhand', title: 'Record', load: () => hh.get(id),
      builder: (context, r, reload) {
        Future<void> confirm(String title, String action, Future<void> Function() call,
            {bool leave = false, bool danger = false}) async {
          final done = await confirmAndRun(context, title: title, action: action, run: call, danger: danger,
            problem: serverWords);
          if (!done) return;
          if (leave) {
            if (context.mounted) Navigator.of(context).pop();
          } else {
            await reload();
          }
        }
        // Someone who is only named here can no longer open the record once their last entry is gone.
        bool losesAccess(Contribution c) => !r.canEdit && c.isMe && r.contributions.where((x) => x.isMe).length == 1;
        final mine = r.sealed ? const <Contribution>[]
          : r.contributions.where((c) => c.isMe && c.state != 'confirmed').toList();
        return [
          Semantics(header: true, child: Text(r.title, style: Theme.of(context).textTheme.titleLarge)),
          Para([r.sealed ? 'Sealed ${dayWords(r.sealedAt)}' : 'Draft, not sealed',
            if (r.version > 1) 'Version ${r.version}', if (r.groupName != null) 'Group: ${r.groupName}',
            if (r.itemTitle != null) 'Registered item: ${r.itemTitle}', 'Started by ${r.createdBy}'].join(' · ')),
          if (r.previousId != null) OutlinedButton(
            onPressed: () => push(context, HumanRecordScreen(id: r.previousId!), reload),
            child: const Text('See the earlier version')),
          if (r.newerId != null) OutlinedButton(
            onPressed: () => push(context, HumanRecordScreen(id: r.newerId!), reload),
            child: const Text('There is a newer version of this record')),
          for (final c in mine) _MyPart(key: ValueKey('mine ${c.id} ${c.state}'), r: r, c: c, hh: hh, reload: reload),
          Section(title: 'What people did', children: [
            if (r.contributions.isEmpty) const Para('Nothing yet.'),
            for (final (i, c) in r.contributions.indexed) ...[
              if (i > 0) const Divider(),
              Wrap(spacing: 8, runSpacing: 4, children: [
                Text(c.isMe ? '${c.name} (you)' : c.name, style: const TextStyle(fontWeight: FontWeight.bold)),
                Tag(c.stateWords)]),
              Text('${c.categoryLabel}, ${dayWords(c.happenedAt)}'),
              if (c.summary.isNotEmpty) Text(c.summary),
              if (c.state == 'disputed' && c.disputeNote.isNotEmpty) Text('Their reason: ${c.disputeNote}'),
              if (c.evidence.isNotEmpty) Hint('Evidence: ${c.evidence.join(', ')}'),
              if (!r.sealed && (r.canEdit || c.isMe || c.addedByMe)) Buttons([TextButton(
                onPressed: () => confirm('Remove this entry about ${c.name}?', 'Remove',
                  () => hh.removeContribution(r.id, c.id), leave: losesAccess(c), danger: true),
                child: Text('Remove', semanticsLabel: 'Remove the entry about ${c.name}'))]),
              ReportContent('humanhand:entry', c.id, 'this entry', mine: c.isMe || c.addedByMe),
            ],
            if (!r.sealed && r.canEdit) Buttons([FilledButton(
              onPressed: () => push(context, AddContributionScreen(record: r), reload),
              child: const Text('Add what a person did'))]),
          ]),
          Section(title: 'How AI was used', children: [
            if (r.aiUses.isEmpty) const Para('No AI use declared.'),
            for (final a in r.aiUses) ...[ActionRow(
              title: Text(a.tool),
              subtitle: Text(a.tasks.isEmpty ? 'tasks not listed' : a.tasks.join(', ')),
              actions: [if (!r.sealed && r.canEdit) TextButton(
                onPressed: () => confirm('Remove ${a.tool}?', 'Remove', () => hh.removeAiUse(r.id, a.id), danger: true),
                child: Text('Remove', semanticsLabel: 'Remove ${a.tool}'))]),
              ReportContent('humanhand:ai_use', a.id, 'this entry', mine: r.isCreator)],
            if (!r.sealed && r.canEdit) AiUseForm(key: const ValueKey('ai'), record: r, hh: hh, reload: reload),
          ]),
          if (!r.sealed && r.canEdit) Section(title: 'Seal the record', children: [
            if (r.blockers.isNotEmpty) Bullets(r.blockers)
            else const Para('Everyone has confirmed. Sealing fixes the record as it is now. Later corrections become a new version.'),
            Buttons([
              FilledButton(onPressed: r.blockers.isNotEmpty ? null
                : () => confirm('Seal it? It can never be edited or deleted afterwards.', 'Seal it', () => hh.seal(r.id)),
                child: const Text('Seal the record')),
              if (r.isCreator) TextButton(
                onPressed: () => confirm('Delete this draft and everything in it?', 'Delete', () => hh.remove(r.id),
                  leave: true, danger: true),
                child: const Text('Delete draft')),
            ]),
          ]),
          ExportSection(key: ValueKey('export ${r.sealed}'), r: r, hh: hh),
          if (r.sealed && r.canEdit && r.newerId == null) Buttons([OutlinedButton(
            onPressed: () async {
              String? next;
              final done = await confirmAndRun(context, title: 'Start a new version?',
                body: 'Others will confirm their part again.', action: 'Start', problem: serverWords,
                run: () async => next = await hh.amend(r.id));
              if (done && context.mounted) await push(context, HumanRecordScreen(id: next!), reload);
            }, child: const Text('Make a corrected version'))]),
          ReportContent('humanhand:record', r.id, 'this record', mine: r.isCreator),
          const Hint(caution),
        ];
      });
  }
}

class _MyPart extends StatefulWidget {
  const _MyPart({super.key, required this.r, required this.c, required this.hh, required this.reload});

  final HumanRecord r;
  final Contribution c;
  final HumanHandClient hh;
  final Future<void> Function() reload;

  @override
  State<_MyPart> createState() => _MyPartState();
}

class _MyPartState extends State<_MyPart> with Busy {
  final _why = TextEditingController();
  bool _disputing = false;

  @override
  void dispose() {
    _why.dispose();
    super.dispose();
  }

  Future<void> _do(Future<void> Function() call) async {
    if (!await run(call)) return;
    if (mounted) setState(() => _disputing = false);
    await widget.reload();
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.c;
    return Section(title: 'Confirm your part', children: [
      Para('${widget.r.createdBy} recorded this about you: ${c.categoryLabel}, ${dayWords(c.happenedAt)}. ${c.summary}'),
      if (c.state == 'disputed') Hint('You disputed this${c.disputeNote.isEmpty ? '.' : ': ${c.disputeNote}'}'),
      if (_disputing) ...[
        PrivateField(controller: _why, label: 'What is wrong?', lines: 3, max: 1000, onChanged: (_) => setState(() {})),
        Buttons([
          FilledButton(onPressed: busy || _why.text.trim().isEmpty ? null
            : () => _do(() => widget.hh.dispute(c.id, _why.text.trim())), child: const Text('Dispute')),
          TextButton(onPressed: () => setState(() => _disputing = false), child: const Text('Cancel')),
        ]),
      ] else Buttons([
        FilledButton(onPressed: busy ? null : () => _do(() => widget.hh.confirm(c.id)),
          child: const Text('Yes, that is right')),
        OutlinedButton(onPressed: () => setState(() => _disputing = true), child: const Text('That is not right')),
      ]),
      Problem(problem),
    ]);
  }
}
