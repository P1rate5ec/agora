import 'package:material_ui/material_ui.dart';

import '../../services.dart';
import '../../widgets/agora_glyph.dart';
import '../private/common.dart';
import 'client.dart';
import 'entry.dart';
import 'form.dart';
import 'match.dart';
import 'words.dart';

/// The Anomaly Drawer: matches, my results, results of my groups.
class AnomalyDrawerScreen extends StatelessWidget {
  const AnomalyDrawerScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    final drawer = AnomalyClient(api.http);
    return LoadedPage<(List<AnomalyEntry>, List<AnomalyMatch>, Map<String, String>)>(
      module: 'anomaly', title: 'Anomaly Drawer',
      load: () async {
        final (entries, matches) = await (drawer.entries(), drawer.matches()).wait;
        var names = <String, String>{};
        if (entries.any((e) => e.groupId != null)) {
          try {
            names = {for (final g in await api.myGroups()) g.id: g.name};
          } catch (_) {
            // Entries are shown without their group's name.
          }
        }
        return (entries, matches, names);
      },
      builder: (context, data, reload) {
        final (entries, matches, groups) = data;
        Widget row(AnomalyEntry e) => ListTile(contentPadding: EdgeInsets.zero,
          leading: const AgoraGlyph('unusual'),
          title: Text(e.title),
          subtitle: Text([
            e.wordsOnDevice ? 'Words kept on your device' : '${e.facts['quantity']}: ${directionText(e.facts['direction']!)}',
            if (e.mine && e.comparing != null) comparingWords(e.comparing),
            if (!e.mine) ?e.authorName,
            ?groups[e.groupId],
            dayWords(e.createdAt),
          ].join(' · ')),
          onTap: () => push(context, AnomalyEntryScreen(id: e.id), reload));
        final shared = entries.where((e) => !e.mine).toList();
        final own = entries.where((e) => e.mine).toList();
        return [
          const Para('Keep the results you cannot explain. If someone else logs the same one, you can both choose to be introduced.'),
          FilledButton(onPressed: () => push(context, const AnomalyFormScreen(), reload), child: const Text('Log a result')),
          if (matches.isNotEmpty) Section(title: 'Matches', children: [
            for (final m in matches) ListTile(contentPadding: EdgeInsets.zero,
              leading: const AgoraGlyph('seek'),
              title: Text(m.personName.isNotEmpty ? m.personName : 'Someone logged a similar result'),
              subtitle: Text('Your entry: ${m.myEntryLabel ?? 'deleted'} · ${matchStatus(m)} · ${dayWords(m.createdOn)}'),
              onTap: () => push(context, AnomalyMatchScreen(id: m.id), reload)),
          ]),
          Section(title: 'My drawer', children: [
            if (own.isEmpty) const Para('Your drawer is empty. Had a result that made no sense? Log it here. Only you can see it.'),
            for (final e in own) row(e),
          ]),
          if (shared.isNotEmpty) Section(title: 'From my groups', children: [for (final e in shared) row(e)]),
          if (matches.isEmpty) const Hint('No matches yet. Most odd results stay unmatched for a long time. We tell you here, and in your notifications, if someone logs a similar one.'),
        ];
      });
  }
}
