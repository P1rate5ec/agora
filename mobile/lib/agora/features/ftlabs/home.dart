import 'package:material_ui/material_ui.dart';

import '../../services.dart';
import '../../widgets/agora_glyph.dart';
import '../../widgets/parts.dart';
import '../../widgets/report_content.dart';
import '../private/common.dart';
import 'client.dart';
import 'project.dart';
import 'request.dart';
import 'words.dart';

/// Fine-tuning labs: our projects, the labs, and the data I gave permission for.
class FtLabsScreen extends StatelessWidget {
  const FtLabsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final ft = FtLabsClient(AgoraScope.of(context).agora.http);
    return LoadedPage<(LabOptions, List<Lab>, List<EngagementRow>, List<MySource>)>(
      module: 'ftlabs', title: 'Fine-tuning labs',
      load: () async {
        final (options, labs, mine, data) = await (ft.options(), ft.labs(), ft.mine(), ft.mySources()).wait;
        return (options, labs, mine, data);
      },
      builder: (context, loaded, reload) {
        final (options, labs, mine, data) = loaded;
        return [
          const Para('Experts adapt a language model to your group’s own work, with your data and your permission.'),
          if (options.practice) const Para('Practice mode: you can go through every step, but the training is only acted out and no real model comes out.'),
          Section(title: 'Projects', children: [
            if (mine.isEmpty) const Para('No project yet. Ask a lab, and the project shows here.'),
            for (final e in mine) ListTile(contentPadding: EdgeInsets.zero, leading: const AgoraGlyph('study'),
              title: Text(e.goal.split('\n').first, maxLines: 2, overflow: TextOverflow.ellipsis),
              subtitle: Text('${statusWords(e.status)} · ${e.asGroup ? '${e.labName} · for ${e.groupName}' : 'lab work for ${e.groupName}'}'),
              onTap: () => push(context, FtProjectScreen(id: e.id), reload)),
          ]),
          Section(title: 'Labs', children: [
            if (labs.isEmpty) const Para('No lab yet. Labs will show here once their experts are ready.'),
            for (final (i, lab) in labs.indexed) ...[
              if (i > 0) const Divider(),
              Wrap(spacing: 8, runSpacing: 4, children: [
                Text(lab.name, style: const TextStyle(fontWeight: FontWeight.bold)), Tag(lab.field)]),
              if (lab.description.isNotEmpty) Text(lab.description),
              Hint(lab.staff.isEmpty ? 'The team is being put together.' : lab.staff.join(', ')),
              Hint(lab.freePlaces == 0 ? 'Full for now. You can still ask; the lab starts when a place is free.'
                : '${lab.freePlaces} of ${lab.capacity} places free'),
              Buttons([FilledButton(onPressed: () => push(context, FtRequestScreen(lab: lab, options: options), reload),
                child: Text('Ask this lab', semanticsLabel: 'Ask ${lab.name}'))]),
              ReportContent('ftlabs:lab', lab.id, 'this lab'),
            ],
          ]),
          if (data.isNotEmpty) Section(title: 'My data', children: [
            const Hint('Data you registered or vouched for. You can withdraw your permission at any time, also after you leave the group.'),
            for (final d in data) ActionRow(
              title: Text(d.name), subtitle: Text('${sourceWords(d.status)} · ${d.groupName}'),
              actions: [if (d.status != 'withdrawn') TextButton(onPressed: () async {
                final done = await confirmAndRun(context, title: 'Withdraw permission?',
                  body: d.engagementStatus == 'handed_over'
                    ? 'The group already has the finished model. It will be told to stop using it.'
                    : 'Training on it stops, and the file and models made from it are removed.',
                  action: 'Withdraw', danger: true, run: () => ft.withdraw(d.id), problem: serverWords);
                if (done) await reload();
              }, child: Text('Withdraw', semanticsLabel: 'Withdraw permission for ${d.name}'))]),
          ]),
        ];
      });
  }
}
