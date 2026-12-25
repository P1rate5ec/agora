import 'package:material_ui/material_ui.dart';

import '../../services.dart';
import '../../widgets/parts.dart';
import '../private/common.dart';
import 'client.dart';
import 'form.dart';
import 'words.dart';

/// One result, with what happens to it.
class AnomalyEntryScreen extends StatelessWidget {
  const AnomalyEntryScreen({super.key, required this.id});

  final String id;

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    final drawer = AnomalyClient(api.http);
    return LoadedPage<(AnomalyEntry, String?)>(
      module: 'anomaly', title: 'Result',
      load: () async {
        final e = await drawer.entry(id);
        String? group;
        if (e.groupId != null) {
          try {
            group = (await api.group(e.groupId!)).name;
          } catch (_) {
            group = 'one of your groups';
          }
        }
        return (e, group);
      },
      builder: (context, data, reload) {
        final (e, group) = data;
        return [
          Semantics(header: true, child: Text(e.title, style: Theme.of(context).textTheme.titleLarge)),
          if (e.wordsOnDevice)
            const Section(children: [Para('You kept the words of this entry on your own device. Agora has codes to compare, not the text. Your saved copy is the only readable one.')])
          else Section(children: [
            for (final k in anomalyFacts) if (e.facts[k]!.isNotEmpty) Padding(padding: const EdgeInsets.only(bottom: 10),
              child: MergeSemantics(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(e.mine ? factLabels[k]! : factLabels[k]!.replaceAll(RegExp(r'\byou\b'), 'they'),
                  style: Theme.of(context).textTheme.labelLarge),
                Text(k == 'direction' ? directionText(e.facts[k]!) : e.facts[k]!),
              ]))),
            if (e.freeText.isNotEmpty) MergeSemantics(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('Notes', style: Theme.of(context).textTheme.labelLarge), Text(e.freeText)])),
          ]),
          Hint('Logged ${e.authorName == null ? '' : 'by ${e.authorName} '}on ${dayWords(e.createdAt)}. '
            '${group == null ? 'Only you can see it.' : 'Everyone in $group can read it.'}'
            '${e.sealedAt == null ? '' : ' Time-stamped on ${dayWords(e.sealedAt)}, so you can show later that you had it by then.'}'),
          if (e.mine) ...[
            Section(title: comparingWords(e.comparing), children: [
              Para(comparingText(e.comparing)),
              if (e.hints.isNotEmpty) Bullets(e.hints),
            ]),
            Buttons([
              FilledButton(onPressed: () => push(context, AnomalyFormScreen(entry: e), reload), child: const Text('Change')),
              TextButton(onPressed: () async {
                final done = await confirmAndRun(context, title: 'Delete this result?',
                  body: 'Its matches end too, unless you already shared names.', action: 'Delete it', danger: true,
                  run: () => drawer.remove(e.id), problem: serverWords);
                if (done && context.mounted) Navigator.of(context).pop();
              }, child: const Text('Delete')),
            ]),
          ],
        ];
      });
  }
}
