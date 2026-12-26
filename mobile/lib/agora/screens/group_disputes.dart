import 'package:material_ui/material_ui.dart';

import '../api/governance.dart';
import '../api/mvp_models.dart' show GroupMember;
import '../features/feature_forms.dart';
import '../features/feature_parts.dart';
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'group_rules.dart';

/// Disputes this member is part of, for one group. A dispute goes to the group's vote first, then to a neutral
/// mediator, then outside.
class DisputesList extends StatelessWidget {
  const DisputesList({super.key, required this.groupId});

  final String groupId;

  @override
  Widget build(BuildContext context) => AgoraLoader<List<Dispute>>(
    load: () => AgoraScope.of(context).agora.governance.disputes(), builder: (context, all, reload) {
      final rows = [for (final d in all) if (d.groupId == groupId || d.groupId == null) d];
      return ListView(padding: const EdgeInsets.only(top: 6, bottom: 32), children: [
        Padding(padding: const EdgeInsets.fromLTRB(12, 6, 12, 6), child: OutlinedButton(key: const Key('open-dispute'),
          onPressed: () async {
            if (await openScreen<Object?>(context, OpenDisputeScreen(groupId: groupId)) != null) await reload();
          }, child: const Text('Open a dispute'))),
        const HelpText('First the group votes. If that does not settle it, a neutral mediator helps, and after that '
          'outside arbitration is possible.'),
        if (rows.isEmpty) const EmptyNote(title: 'No disputes', text: 'Only the people in a dispute see it here.'),
        for (final d in rows) Panel(title: disputeKinds[d.kind] ?? 'A dispute', onTap: () async {
          await openScreen<void>(context, DisputeScreen(disputeId: d.id));
          await reload();
        }, children: [Tags([Tag(d.statusWords, strong: d.status == 'mediation')]), Words(d.statement, maxLines: 3)]),
      ]);
    });
}

typedef _DisputeData = ({Dispute dispute, Map<String, String> names, List<String> notes, String me});

/// One dispute: what it is about, where it stands, and what this member can do now.
class DisputeScreen extends StatelessWidget {
  const DisputeScreen({super.key, required this.disputeId});

  final String disputeId;

  Future<_DisputeData> _load(AgoraServices s) async {
    final d = await s.agora.governance.dispute(disputeId);
    final group = d.groupId;
    // The people of the group are only names here: a mediator is not a member and gets the dispute without them.
    final names = group == null ? <String, String>{}
      : await s.agora.groupMembers(group).then(namesOf).catchError((_) => <String, String>{});
    return (dispute: d, names: names, notes: d.mediate ? await s.agora.governance.notes(disputeId) : <String>[],
      me: (await s.agora.me()).userId);
  }

  @override
  Widget build(BuildContext context) {
    final s = AgoraScope.of(context), api = s.agora.governance;
    return Scaffold(appBar: AppBar(title: const Text('Dispute')),
      body: AgoraLoader<_DisputeData>(load: () => _load(s),
        missing: 'This dispute is not here any more.', builder: (context, data, reload) {
          final (dispute: d, :names, :notes, :me) = data;
          String name(String id) => id == me ? 'You' : names[id] ?? 'A member';
          Future<void> answer(bool accept) async {
            final done = await confirmAndRun(context, title: accept ? 'Accept this resolution?' : 'Turn this resolution down?',
              body: accept ? 'When everyone accepts, the dispute is settled.'
                : 'The mediator can propose another one, or the dispute goes on outside Agora.',
              action: accept ? 'Accept' : 'Turn down', run: () => api.respond(d.id, accept));
            if (done) await reload();
          }
          final mine = d.responses[me];
          return ListView(padding: const EdgeInsets.only(top: 6, bottom: 32), children: [
            Panel(title: disputeKinds[d.kind] ?? 'A dispute', children: [
              Tags([Tag(d.statusWords, strong: true)]),
              Words(d.statement),
              Facts([('About', d.about), ('Between', d.parties.map(name).join(', ')), ('Outcome', d.outcome)]),
              ReportContent('governance:dispute', d.id, 'what is written in this dispute'),
              if (d.status == 'group_vote' && d.groupId != null) Buttons([OutlinedButton(
                onPressed: () => openScreen<void>(context,
                  GroupRulesScreen(groupId: d.groupId!, initialTab: GroupRulesScreen.votesTab)),
                child: const Text('Open the vote'))]),
            ]),
            if (d.resolution case final text?) Panel(title: 'Proposed resolution', children: [
              Words(text),
              for (final e in d.responses.entries) Quiet('${name(e.key)}: ${e.value.startsWith('accept') ? 'accepted' : 'turned down'}'),
              if (d.status == 'mediation' && !d.mediate && mine == null) Buttons([
                FilledButton(key: const Key('dispute-accept'), onPressed: () => answer(true), child: const Text('Accept')),
                OutlinedButton(key: const Key('dispute-reject'), onPressed: () => answer(false), child: const Text('Turn down')),
              ]),
            ]),
            if (d.mediate) Panel(title: 'You are the mediator', children: [
              const Quiet('Only you can read your notes.'),
              for (final n in notes) Words(n),
              Buttons([
                OutlinedButton(onPressed: () async {
                  final done = await writeText(context, title: 'Add a note', label: 'Note', action: 'Keep it', maxLength: 5000, required: true,
                    run: (t) => api.addNote(d.id, t));
                  if (done) await reload();
                }, child: const Text('Add a note')),
                FilledButton(onPressed: () async {
                  final done = await writeText(context, title: 'Propose a resolution', label: 'Resolution', action: 'Propose it', maxLength: 5000,
                    required: true,
                    run: (t) => api.proposeResolution(d.id, t));
                  if (done) await reload();
                }, child: const Text('Propose a resolution')),
              ]),
            ]),
          ]);
        }));
  }
}

/// Opens a dispute with other people of the group.
class OpenDisputeScreen extends StatefulWidget {
  const OpenDisputeScreen({super.key, required this.groupId});

  final String groupId;

  @override
  State<OpenDisputeScreen> createState() => _OpenDisputeScreenState();
}

class _OpenDisputeScreenState extends State<OpenDisputeScreen> {
  final _about = TextEditingController(), _statement = TextEditingController();
  final _parties = <String>{};
  String _kind = 'contribution';

  @override
  void dispose() {
    _about.dispose();
    _statement.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final s = AgoraScope.of(context);
    return FormPage(title: 'Open a dispute', action: 'Open it',
      dirty: () => _about.text.trim().isNotEmpty || _statement.text.trim().isNotEmpty || _parties.isNotEmpty,
      check: () => _about.text.trim().isEmpty ? 'Say what it is about.'
        : _parties.isEmpty ? 'Choose who it is with.' : _statement.text.trim().isEmpty ? 'Say what happened.' : null,
      run: () => s.agora.governance.openDispute(groupId: widget.groupId, kind: _kind, about: _about.text.trim(),
        parties: _parties.toList(), statement: _statement.text.trim()),
      children: [
        const Text('The group is asked to vote on it first. The people you name are told. '
          'If somebody is in danger or breaks the rules, report them instead.'),
        Choice<String>(label: 'What kind of dispute?', value: _kind, options: disputeKinds,
          onChanged: (v) => setState(() => _kind = v)),
        Field(label: 'What is it about?', helper: 'For example, the paper or the piece of work.', controller: _about,
          maxLength: 200),
        Padding(padding: const EdgeInsets.only(top: 12), child: Semantics(header: true,
          child: Text('Who is it with?', style: Theme.of(context).textTheme.titleSmall))),
        FutureBuilder<List<GroupMember>>(future: _members ??= _others(s), builder: (context, snap) {
          final people = snap.data ?? const <GroupMember>[];
          if (snap.hasError) return const Text('The members could not be loaded. Go back and try again.');
          if (!snap.hasData) return const LinearProgressIndicator(semanticsLabel: 'Loading the members');
          if (people.isEmpty) return const Text('There is nobody else in this group.');
          return Column(children: [for (final m in people) CheckboxListTile(contentPadding: EdgeInsets.zero,
            value: _parties.contains(m.userId), title: Text(m.displayName.isEmpty ? 'A member' : m.displayName),
            onChanged: (on) => setState(() => on! ? _parties.add(m.userId) : _parties.remove(m.userId)))]);
        }),
        Field(label: 'What happened, and what would settle it?', controller: _statement, maxLength: 5000, lines: 6),
      ]);
  }

  Future<List<GroupMember>>? _members;

  Future<List<GroupMember>> _others(AgoraServices s) async {
    final (me, all) = await (s.agora.me(), s.agora.groupMembers(widget.groupId)).wait;
    return [for (final m in all) if (!m.isAgent && m.userId != me.userId) m];
  }
}
