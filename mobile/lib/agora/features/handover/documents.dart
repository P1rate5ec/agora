import 'package:material_ui/material_ui.dart';

import '../../api/agora_models.dart';
import '../../services.dart';
import '../../widgets/errors.dart';
import '../../widgets/loader.dart';
import '../../widgets/parts.dart';
import '../../widgets/report_content.dart';
import '../private/common.dart';
import 'client.dart';

/// What former members filed with a group.
class HandoverDocumentsScreen extends StatelessWidget {
  const HandoverDocumentsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    final ho = HandoverClient(api.http);
    return LoadedPage<List<AgoraGroup>>(module: 'handover', title: 'Filed handovers', load: api.myGroups,
      builder: (context, groups, _) => [GroupPick(key: const ValueKey('pick'), groups: groups,
        prompt: 'Choose a group to read what former members left behind.',
        builder: (g) => _Documents(groupId: g.id, ho: ho))]);
  }
}

class _Documents extends StatefulWidget {
  const _Documents({required this.groupId, required this.ho});

  final String groupId;
  final HandoverClient ho;

  @override
  State<_Documents> createState() => _DocumentsState();
}

class _DocumentsState extends State<_Documents> {
  late Future<List<GroupHandover>> _docs = widget.ho.documents(widget.groupId);

  void _reload() => setState(() { _docs = widget.ho.documents(widget.groupId); });

  @override
  Widget build(BuildContext context) => FutureBuilder(future: _docs, builder: (context, snap) {
    if (snap.connectionState != ConnectionState.done) {
      return const Center(child: CircularProgressIndicator(semanticsLabel: 'Loading documents'));
    }
    if (snap.hasError) return AgoraErrorState(error: snap.error!, onRetry: _reload);
    final docs = snap.data!;
    if (docs.isEmpty) return const Section(children: [Para('No handovers have been filed for this group yet.')]);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      for (final d in docs) Section(key: ValueKey(d.id), children: [
        More(title: d.approvedAt == null ? d.title : '${d.title} · ${dayWords(d.approvedAt)}', children: [
          if (d.draftByAi) const Hint('AI helped write this; the author checked and filed it.'),
          SelectableText(d.document),
          Buttons([
            OutlinedButton(onPressed: () => shareText(context, d.document, subject: d.title),
              child: const Text('Share a copy')),
            if (d.canRemove) TextButton(onPressed: () async {
              final done = await confirmAndRun(context, title: 'Remove this document from the group?',
                action: 'Yes, remove', danger: true, problem: serverWords,
                run: () async {
                  await widget.ho.withdraw(widget.groupId, d.id);
                  if (context.mounted) showAgoraSnack(context, 'Removed.');
                });
              if (done && mounted) _reload();
            }, child: const Text('Remove')),
          ]),
          ReportContent('handover:document', d.id, 'this document'),
        ]),
      ]),
    ]);
  });
}
