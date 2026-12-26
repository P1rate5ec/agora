import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import '../widgets/safety_menu.dart';
import 'ai_client.dart';
import 'ai_common.dart';

const _signed = {'author': 'wrote and signed it', 'endorse': 'read it and endorsed it',
  'agora': 'ran the tests and signed the result'};

/// One version of a skill: what it tells the assistant, who stands behind it, and installing it.
class SkillScreen extends StatelessWidget {
  const SkillScreen({super.key, required this.versionId});

  final String versionId;

  @override
  Widget build(BuildContext context) => AiGate(feature: Feature.signedSkills, title: 'Skill',
    child: Scaffold(
      appBar: AppBar(title: const Text('Skill')),
      body: AgoraLoader<Skill>(load: () => aiOf(context).skill(versionId),
        builder: (context, s, _) => AiPage(children: [
          Padding(padding: const EdgeInsets.fromLTRB(16, 16, 16, 4), child: Semantics(header: true,
            child: Text(s.name, style: Theme.of(context).textTheme.headlineSmall))),
          if (s.description.isNotEmpty) Para(s.description),
          HelpText('${s.statusWords} · ${s.facts}'),
          if (s.withdrawn != null) Padding(padding: const EdgeInsets.all(16), child: ProblemText(s.withdrawn!)),
          if (s.problem != null) Padding(padding: const EdgeInsets.all(16),
            child: ProblemText('${s.problem} It cannot be installed right now.')),
          if (s.latestId != null && s.latestId != s.id)
            for (final v in s.versions) if (v.id == s.latestId && v.version > s.version) ListTile(
              title: Text('Version ${v.version} is newer'), trailing: const Icon(Icons.chevron_right),
              onTap: () => Navigator.of(context).pushReplacement(MaterialPageRoute<void>(
                builder: (_) => SkillScreen(versionId: v.id)))),
          if (s.installable) _Install(skill: s),
          if (s.instructions != null) ...[
            const SectionTitle('What it tells the assistant'),
            Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 4), child: ReadText(s.instructions!)),
          ],
          if (s.tools.isNotEmpty) ...[
            const SectionTitle('Written for these tools'),
            for (final t in s.tools) Para('• $t'),
          ],
          if (s.signers.isNotEmpty) ...[
            const SectionTitle('Who stands behind it'),
            for (final x in s.signers) Para('${x.name} ${_signed[x.kind] ?? 'signed it'}'),
            const HelpText('A signature ties a name to this exact text. It does not mean the text is free of mistakes. '
              'You can check the signatures yourself on the Agora website.'),
          ],
          if (s.findings.isNotEmpty) ...[
            const SectionTitle('Automatic text check'),
            for (final f in s.findings) Para('• $f'),
          ],
          if (s.tests.isNotEmpty) ...[
            const SectionTitle('Tests'),
            for (final t in s.tests) ListTile(title: Text(t.name), subtitle: Text(t.input)),
          ],
          Padding(padding: const EdgeInsets.symmetric(horizontal: 8),
            child: ReportContent('signedskills:version', s.id, 'this skill', mine: s.mine)),
          if (!s.mine && s.authorId.isNotEmpty) Buttons([
            TextButton(onPressed: () => reportContent(context, kind: 'user', targetId: s.authorId,
              targetUserId: s.authorId), child: Text('Report ${s.authorName}')),
            TextButton(onPressed: () => confirmBlock(context, s.authorName,
              () => AgoraScope.of(context).agora.block(s.authorId)), child: Text('Block ${s.authorName}')),
          ]),
        ]))));
}

class _Install extends StatefulWidget {
  const _Install({required this.skill});

  final Skill skill;

  @override
  State<_Install> createState() => _InstallState();
}

class _InstallState extends State<_Install> with AiBusy {
  String? _pick;
  int _version = 0;

  @override
  Widget build(BuildContext context) {
    final ai = aiOf(context);
    final s = widget.skill;
    return AiPart<(List<SkillPlace>, List<SkillInstall>)>(key: ValueKey(_version),
      load: () async => (await ai.skillPlaces(), await ai.installs()), problem: 'Could not load where you can use it.',
      builder: (context, d, _) {
        final here = [for (final i in d.$2) if (i.versionId == s.id) i];
        final used = {for (final i in here) i.target.key};
        final free = [for (final p in d.$1) if (!used.contains(p.key)) p];
        final place = free.where((p) => p.key == _pick).firstOrNull ?? free.firstOrNull;
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          const SectionTitle('Use it'),
          if (here.isNotEmpty) Para('In use in ${here.map((i) => i.target.name).join(', ')}.'),
          if (place != null) ...[
            ChoiceRow(label: 'Where', value: place.key, options: [for (final p in free) (p.key, p.title)],
              onChanged: (v) => setState(() => _pick = v)),
            problemLine,
            Buttons([FilledButton(key: const Key('install-skill'), onPressed: busy ? null : () async {
              if (await act(() => ai.installSkill(s.id, place), done: '${s.name} is now used in ${place.name}') && mounted) {
                setState(() { _pick = null; _version++; });
              }
            }, child: Text(busy ? 'Installing…' : 'Install'))]),
          ] else if (here.isEmpty) const Para('You can install skills in groups you run and on your own assistant. You '
            'have neither yet.'),
          const HelpText('It gives the assistant no new permissions. You are told when a new version is out or this '
            'one is withdrawn.'),
        ]);
      });
  }
}
