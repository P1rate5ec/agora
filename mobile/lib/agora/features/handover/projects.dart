import 'package:material_ui/material_ui.dart';

import '../../api/agora_models.dart';
import '../../screens/profile.dart';
import '../../services.dart';
import '../../widgets/errors.dart';
import '../../widgets/parts.dart';
import '../private/common.dart';
import 'client.dart';

String _projectStatus(String s) => switch (s) {
  'open' => 'Looking for someone', 'agreed' => 'Agreed', _ => 'Closed' };

String _matchStatus(String s) => switch (s) {
  'offered' => 'Asked', 'interested' => 'Interested', 'terms_proposed' => 'Waiting for their answer to your terms',
  'agreed' => 'Agreed', 'declined' => 'Said no', 'ended' => 'Ended', _ => 'Closed' };

/// A group's stalled projects and the people offering to finish them.
class HandoverProjectsScreen extends StatelessWidget {
  const HandoverProjectsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    final ho = HandoverClient(api.http);
    return LoadedPage<List<AgoraGroup>>(module: 'handover', title: 'Stalled projects', load: api.myGroups,
      builder: (context, groups, _) => [GroupPick(key: const ValueKey('pick'), groups: groups,
        prompt: 'Choose a group to list work that needs someone to finish it.',
        builder: (g) => _Projects(groupId: g.id, ho: ho))]);
  }
}

class _Projects extends StatefulWidget {
  const _Projects({required this.groupId, required this.ho});

  final String groupId;
  final HandoverClient ho;

  @override
  State<_Projects> createState() => _ProjectsState();
}

class _ProjectsState extends State<_Projects> {
  late Future<List<Project>> _projects = widget.ho.projects(widget.groupId);

  Future<void> _reload() async {
    final next = widget.ho.projects(widget.groupId);
    setState(() { _projects = next; });
    try {
      await next;
    } catch (_) {
      // The builder shows it.
    }
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    OutlinedButton(onPressed: () => push(context, _ListProject(groupId: widget.groupId, ho: widget.ho), _reload),
      child: const Text('List a stalled project')),
    FutureBuilder(future: _projects, builder: (context, snap) {
      if (snap.hasError) return AgoraErrorState(error: snap.error!, onRetry: _reload);
      final list = snap.data;
      if (list == null) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Loading projects'));
      if (list.isEmpty) return const Section(children: [Para('This group has not listed anything.')]);
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        for (final p in list) _ProjectCard(key: ValueKey(p.id), p: p, ho: widget.ho, reload: _reload),
      ]);
    }),
  ]);
}

class _ProjectCard extends StatefulWidget {
  const _ProjectCard({super.key, required this.p, required this.ho, required this.reload});

  final Project p;
  final HandoverClient ho;
  final Future<void> Function() reload;

  @override
  State<_ProjectCard> createState() => _ProjectCardState();
}

class _ProjectCardState extends State<_ProjectCard> with Busy {
  int? _found;

  Future<void> _find() async {
    Project? next;
    if (!await run(() async => next = await widget.ho.findPeople(widget.p.id)) || !mounted) return;
    setState(() => _found = next!.newOffers);
    await widget.reload();
  }

  Future<void> _confirm(String title, String action, Future<void> Function() call) async {
    final done = await confirmAndRun(context, title: title, action: action, run: call, problem: serverWords);
    if (done) await widget.reload();
  }

  @override
  Widget build(BuildContext context) {
    final p = widget.p;
    final found = _found;
    return Section(title: p.title, children: [
      Align(alignment: AlignmentDirectional.centerStart, child: Tag(_projectStatus(p.status))),
      if (p.summary.isNotEmpty) Para(p.summary),
      Hint(['Credit offered: ${p.credit}', if (p.skills.isNotEmpty) 'Needs: ${p.skills.join(', ')}',
        'Asked ${p.offeredCount} ${p.offeredCount == 1 ? 'person' : 'people'}',
        if (p.onBoard) 'On the open board'].join(' · ')),
      for (final m in p.matches) ...[
        const Divider(),
        _Match(key: ValueKey(m.id), p: p, m: m, ho: widget.ho, reload: widget.reload),
      ],
      if (found != null) Semantics(liveRegion: true, child: Para(found > 0
        ? 'Asked $found more ${found == 1 ? 'person' : 'people'}. Their names appear here if they are interested.'
        : 'Nobody new to ask right now.')),
      Problem(problem),
      Buttons([
        if (p.status == 'open') OutlinedButton(onPressed: busy ? null : _find, child: const Text('Find people')),
        if (p.canManage && p.status != 'closed') TextButton(
          onPressed: () => _confirm('Close this listing? Open offers end.', 'Yes, close',
            () => widget.ho.closeProject(p.id)), child: const Text('Close listing')),
        if (p.canManage && p.status != 'open') TextButton(
          onPressed: () => _confirm('Look for someone again?', 'Yes, reopen', () => widget.ho.reopen(p.id)),
          child: const Text('Reopen')),
      ]),
    ]);
  }
}

class _Match extends StatefulWidget {
  const _Match({super.key, required this.p, required this.m, required this.ho, required this.reload});

  final Project p;
  final ProjectMatch m;
  final HandoverClient ho;
  final Future<void> Function() reload;

  @override
  State<_Match> createState() => _MatchState();
}

class _MatchState extends State<_Match> with Busy {
  late final _terms = TextEditingController(text: widget.m.terms);
  bool _writing = false;

  @override
  void dispose() {
    _terms.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    if (!await run(() => widget.ho.sendTerms(widget.p.id, widget.m.id, _terms.text)) || !mounted) return;
    setState(() => _writing = false);
    await widget.reload();
  }

  @override
  Widget build(BuildContext context) {
    final p = widget.p;
    final m = widget.m;
    final live = p.status == 'open' && (m.status == 'interested' || m.status == 'terms_proposed');
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
        SmallTap(onTap: () => push(context, ProfileScreen(userId: m.userId)), child: Text(m.name)),
        Tag(_matchStatus(m.status)),
      ]),
      if (m.terms != null) Text('Terms: ${m.terms}'),
      if (live && p.canManage) Buttons([
        FilledButton(onPressed: () => setState(() => _writing = !_writing),
          child: Text(m.status == 'terms_proposed' ? 'Change terms' : 'Offer terms')),
        TextButton(onPressed: () async {
          final done = await confirmAndRun(context, title: 'Close the offer to ${m.name}?', action: 'Yes, decline',
            run: () => widget.ho.declineMatch(p.id, m.id), problem: serverWords);
          if (done) await widget.reload();
        }, child: const Text('Decline')),
      ]),
      if (_writing && live) ...[
        PrivateField(controller: _terms, label: 'Credit terms', lines: 3, max: 2000, onChanged: (_) => setState(() {}),
          help: 'What they get for finishing it. Once accepted, this is kept on record for both sides.'),
        Buttons([FilledButton(onPressed: busy || _terms.text.trim().isEmpty ? null : _send,
          child: const Text('Send terms'))]),
      ],
      Problem(problem),
    ]);
  }
}

class _ListProject extends StatefulWidget {
  const _ListProject({required this.groupId, required this.ho});

  final String groupId;
  final HandoverClient ho;

  @override
  State<_ListProject> createState() => _ListProjectState();
}

class _ListProjectState extends State<_ListProject> with Busy {
  final _title = TextEditingController(), _summary = TextEditingController(), _skills = TextEditingController(),
    _credit = TextEditingController();
  bool _rights = false, _board = false, _sent = false;

  @override
  void dispose() {
    for (final c in [_title, _summary, _skills, _credit]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _send() async {
    if (_title.text.trim().isEmpty || _credit.text.trim().isEmpty) {
      return setState(() => problem = 'Give a title and say what credit you offer.');
    }
    final done = await run(() => widget.ho.listProject(widget.groupId, title: _title.text.trim(),
      summary: _summary.text.trim(), skills: splitList(_skills.text).take(15).toList(), credit: _credit.text.trim(),
      rightsConfirmed: _rights, onBoard: _board));
    if (!done || !mounted) return;
    _sent = true;
    Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) => FeatureGate(module: 'handover', title: 'List a stalled project',
    child: KeepTyped(typed: () => !_sent && [_title, _summary, _skills, _credit].any((c) => c.text.trim().isNotEmpty),
      child: Scaffold(appBar: AppBar(title: const Text('List a stalled project')), body: SafeArea(child: PageBody(children: [
        Section(children: [
          PrivateField(controller: _title, label: 'Title', max: 300, help: 'Private until terms are agreed.'),
          PrivateField(controller: _summary, label: 'Where it stands', lines: 4, max: 5000,
            help: 'Private until terms are agreed.'),
          PrivateField(controller: _skills, label: 'Skills needed, separated by commas',
            help: 'Shown to people before anything is agreed, so do not name the project here.'),
          PrivateField(controller: _credit, label: 'Credit offered', max: 1000,
            help: 'Also shown beforehand. For example: first authorship on the paper.'),
          CheckboxListTile(contentPadding: EdgeInsets.zero, controlAffinity: ListTileControlAffinity.leading,
            title: const Text('Also show the anonymous description on the open board'), value: _board,
            onChanged: (v) => setState(() => _board = v ?? false)),
          CheckboxListTile(contentPadding: EdgeInsets.zero, controlAffinity: ListTileControlAffinity.leading,
            title: const Text('I may offer this work: our group, and any funder or institution, allow it'),
            value: _rights, onChanged: (v) => setState(() => _rights = v ?? false)),
          Problem(problem),
          Buttons([FilledButton(onPressed: busy || !_rights ? null : _send, child: const Text('List project'))]),
        ]),
      ])))));
}
