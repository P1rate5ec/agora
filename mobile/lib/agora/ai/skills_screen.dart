import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../screens/support.dart' show agoraWebUrl, webPage;
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'ai_client.dart';
import 'ai_common.dart';
import 'skill_screen.dart';

/// Signed Skills: instructions for AI assistants, written and signed by verified experts. Browse, install and
/// remove them here; writing and signing stay on the web.
class SignedSkillsScreen extends StatelessWidget {
  const SignedSkillsScreen({super.key, this.initialTab = 0, this.webBase = agoraWebUrl});

  final int initialTab;
  final String webBase;

  @override
  Widget build(BuildContext context) => AiGate(feature: Feature.signedSkills, title: 'Signed Skills',
    child: DefaultTabController(length: 3, initialIndex: initialTab, child: Builder(builder: (context) => Scaffold(
      appBar: AppBar(title: const Text('Signed Skills'), bottom: const TabBar(
        tabs: [Tab(text: 'Browse'), Tab(text: 'Installed'), Tab(text: 'Mine')])),
      body: TabBarView(children: [const _Browse(), const _Installed(), _Mine(webBase: webBase)])))));
}

Future<void> _openSkill(BuildContext context, String versionId) => Navigator.of(context).push(
  MaterialPageRoute<void>(builder: (_) => SkillScreen(versionId: versionId)));

class _SkillTile extends StatelessWidget {
  const _SkillTile(this.skill);

  final Skill skill;

  @override
  Widget build(BuildContext context) => ListTile(title: Text(skill.name),
    subtitle: Text([if (skill.description.isNotEmpty) skill.description, skill.statusWords, skill.facts].join('\n')),
    trailing: const Icon(Icons.chevron_right), onTap: () => _openSkill(context, skill.id));
}

class _Browse extends StatefulWidget {
  const _Browse();

  @override
  State<_Browse> createState() => _BrowseState();
}

class _BrowseState extends State<_Browse> with AutomaticKeepAliveClientMixin, AiBusy {
  static const _page = 50;

  final _q = TextEditingController();
  Timer? _wait;
  String _words = '';
  List<Skill> _more = const [];
  bool _end = false;

  @override
  bool get wantKeepAlive => true;

  @override
  void dispose() {
    _wait?.cancel();
    _q.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final ai = aiOf(context);
    return AiPage(children: [
      const Para('A skill is a set of instructions for an AI assistant. Each one here is signed by its author and '
        'passed its tests. That shows who stands behind the text. It does not promise that the text is right for '
        'you: read it before you install it.'),
      Padding(padding: const EdgeInsets.fromLTRB(16, 4, 16, 4), child: TextField(controller: _q, maxLength: 200,
        decoration: const InputDecoration(labelText: 'Search skills', counterText: ''),
        onChanged: (v) {
          _wait?.cancel();
          _wait = Timer(const Duration(milliseconds: 300), () {
            if (mounted) setState(() { _words = v.trim(); _more = const []; _end = false; });
          });
        })),
      AiPart<List<Skill>>(key: ValueKey(_words), load: () => ai.skills(q: _words), problem: 'Could not load skills.',
        builder: (context, first, _) {
          final rows = [...first, ..._more];
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (rows.isEmpty) HelpText(_words.isEmpty ? 'No skills yet.' : 'No published skill has all of these words.'),
            for (final s in rows) _SkillTile(s),
            if (first.length == _page && !_end) Buttons([OutlinedButton(
              onPressed: busy ? null : () => act(() async {
                final next = await ai.skills(q: _words, offset: rows.length);
                final have = {for (final r in rows) r.id};
                if (mounted) {
                  setState(() {
                    _more = [..._more, for (final r in next) if (!have.contains(r.id)) r];
                    _end = next.length < _page;
                  });
                }
              }),
              child: const Text('Show more'))]),
          ]);
        }),
      problemLine,
    ]);
  }
}

class _Installed extends StatelessWidget {
  const _Installed();

  @override
  Widget build(BuildContext context) => AgoraLoader<List<SkillInstall>>(load: aiOf(context).installs,
    builder: (context, installs, reload) {
      final places = {for (final i in installs) i.target.key: i.target};
      return AiPage(children: [
        if (installs.isEmpty) const Para('Nothing installed. Skills you add to your groups or your own assistant show '
          'up here.'),
        for (final p in places.values) ...[
          SectionTitle(p.title),
          for (final i in installs) if (i.target.key == p.key)
            _InstallRow(key: ValueKey(i.id), install: i, reload: reload),
        ],
        if (installs.isNotEmpty) const HelpText("A skill never gives an assistant new permissions. In a group it is "
          "used only while the group's assistant is on."),
      ]);
    });
}

class _InstallRow extends StatefulWidget {
  const _InstallRow({super.key, required this.install, required this.reload});

  final SkillInstall install;
  final Future<void> Function() reload;

  @override
  State<_InstallRow> createState() => _InstallRowState();
}

class _InstallRowState extends State<_InstallRow> with AiBusy {
  @override
  Widget build(BuildContext context) {
    final i = widget.install;
    final ai = aiOf(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      ListTile(title: Text(i.name), subtitle: Text([
          'version ${i.version} · ${i.statusWords}',
          if (i.why.isNotEmpty) '${i.why}${i.status == 'ok' ? '' : ' The assistant does not use it.'}',
          if (i.updateVersion != null) 'Version ${i.updateVersion} is out.'
            '${i.updateChanges.isEmpty ? '' : ' What changed: ${i.updateChanges}'}',
        ].join('\n')),
        trailing: const Icon(Icons.chevron_right), onTap: () => _openSkill(context, i.versionId)),
      problemLine,
      if (!i.canManage) const HelpText('A group admin can change this.')
      else Buttons([
        if (i.updateVersion != null) FilledButton(onPressed: busy ? null : () async {
          if (await act(() => ai.updateSkill(i.id), done: '${i.name} updated')) await widget.reload();
        }, child: Text('Update to version ${i.updateVersion}')),
        TextButton(key: Key('remove-skill-${i.id}'), onPressed: () async {
          if (await confirmAndRun(context, title: 'Remove ${i.name} from ${i.target.name}?', action: 'Remove',
              danger: true, problem: aiError, run: () => ai.uninstallSkill(i.id))) {
            await widget.reload();
          }
        }, child: Text('Remove', semanticsLabel: 'Remove ${i.name} from ${i.target.name}')),
      ]),
    ]);
  }
}

class _Mine extends StatelessWidget {
  const _Mine({required this.webBase});

  final String webBase;

  @override
  Widget build(BuildContext context) {
    final url = webPage('/signed-skills/new', base: webBase);
    return AgoraLoader<List<Skill>>(load: aiOf(context).mySkills, builder: (context, rows, _) => AiPage(children: [
      const Para('Writing, testing and signing a skill is done on the Agora website. Your signing key stays in your '
        'browser, so a skill cannot be signed from the phone.'),
      if (url != null) Buttons([OutlinedButton(onPressed: () async {
        await Clipboard.setData(ClipboardData(text: '$url'));
        if (context.mounted) showAgoraSnack(context, 'Link copied. Open it on your computer.');
      }, child: const Text('Copy the link to write a skill'))]),
      if (rows.isEmpty) const HelpText('You have not written a skill.'),
      for (final s in rows) _SkillTile(s),
    ]));
  }
}
