import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../api/governance.dart';
import '../api/group_admin.dart' show PersonRow;
import '../api/mvp_models.dart' show GroupMember;
import '../features/feature_forms.dart';
import '../features/feature_parts.dart';
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'group_disputes.dart';

/// A group's rules and votes: what it agreed on, what is being decided, and disputes in the group. The web has the same
/// three parts on its governance page.
class GroupRulesScreen extends StatelessWidget {
  const GroupRulesScreen({super.key, required this.groupId, this.initialTab = 0});

  static const votesTab = 1, disputesTab = 2;

  final String groupId;
  final int initialTab;

  @override
  Widget build(BuildContext context) => ToolTabs(title: 'Rules and votes', initial: initialTab, tabs: [
    ('Rules', _Rules(groupId)), ('Votes', _Votes(groupId)), ('Disputes', DisputesList(groupId: groupId))]);
}

/// People of a group by id, for names beside votes and disputes.
Map<String, String> namesOf(List<GroupMember> members) => {
  for (final m in members) m.userId: m.displayName.isEmpty ? 'A member' : m.displayName};

class _Rules extends StatelessWidget {
  const _Rules(this.groupId);

  final String groupId;

  Future<(AgoraGroup, Charter)> _load(AgoraServices s) async {
    final (group, charter) = await (s.agora.group(groupId), s.agora.governance.charter(groupId)).wait;
    return (group, charter);
  }

  Future<void> _choose(BuildContext context, bool vote, Future<void> Function() reload) async {
    final done = await openScreen<Object?>(context, _ChooseRules(groupId: groupId, vote: vote));
    if (done == null || !context.mounted) return;
    showAgoraSnack(context, vote ? 'The vote is open. Everyone in the group is told.' : 'These are the group\'s rules now.');
    await reload();
  }

  @override
  Widget build(BuildContext context) => AgoraLoader<(AgoraGroup, Charter)>(load: () => _load(AgoraScope.of(context)),
    missing: 'This group is not here any more.', builder: (context, d, reload) {
      final (group, c) = d;
      return ListView(padding: const EdgeInsets.only(top: 6, bottom: 32), children: [
        Panel(title: c.adopted ? charterTemplates[c.template] ?? 'Our rules' : 'No rules chosen yet', children: [
          Quiet(c.adopted ? 'Version ${c.version}' : 'Until the group chooses, the standard rules below apply.'),
          Facts(c.words),
          if (c.adopted) Buttons([OutlinedButton(key: const Key('change-rules'),
            onPressed: () => _choose(context, true, reload), child: const Text('Propose other rules'))])
          else if (group.isAdmin) Buttons([FilledButton(key: const Key('adopt-rules'),
            onPressed: () => _choose(context, false, reload), child: const Text('Choose rules'))])
          else const Quiet('An admin can choose them.'),
        ]),
        const HelpText("These are the group's own rules, not a legal document."),
      ]);
    });
}

class _ChooseRules extends StatefulWidget {
  const _ChooseRules({required this.groupId, required this.vote});

  final String groupId;
  final bool vote;

  @override
  State<_ChooseRules> createState() => _ChooseRulesState();
}

class _ChooseRulesState extends State<_ChooseRules> {
  String _template = 'standard';

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora.governance;
    return FormPage(title: widget.vote ? 'Propose other rules' : 'Choose rules',
      action: widget.vote ? 'Open the vote' : 'Use these rules',
      run: () async {
        if (widget.vote) {
          await api.propose(widget.groupId, action: 'change_charter', payload: {'template': _template},
            title: 'Change our rules to: ${charterTemplates[_template]}');
        } else {
          await api.adopt(widget.groupId, _template);
        }
        return true;
      },
      children: [
        Text(widget.vote ? 'The group votes on this under its present rules.'
          : 'You can choose them once. After that, a change needs a vote.'),
        RadioGroup<String>(groupValue: _template, onChanged: (v) => setState(() => _template = v ?? _template),
          child: Column(children: [for (final MapEntry(key: id, value: name) in charterTemplates.entries)
            RadioListTile<String>(contentPadding: EdgeInsets.zero, value: id, title: Text(name),
              subtitle: Text(charterTemplateWords(id)))])),
      ]);
  }
}

typedef _VotesData = (List<Proposal> votes, Map<String, String> names, String me);

class _Votes extends StatelessWidget {
  const _Votes(this.groupId);

  final String groupId;

  Future<_VotesData> _load(AgoraServices s) async {
    final (votes, members, me) =
      await (s.agora.governance.proposals(groupId), s.agora.groupMembers(groupId), s.agora.me()).wait;
    return (votes, namesOf(members), me.userId);
  }

  @override
  Widget build(BuildContext context) => AgoraLoader<_VotesData>(
    load: () => _load(AgoraScope.of(context)), builder: (context, d, reload) {
      final (votes, names, me) = d;
      return ListView(padding: const EdgeInsets.only(top: 6, bottom: 32), children: [
        Padding(padding: const EdgeInsets.fromLTRB(12, 6, 12, 6), child: FilledButton(key: const Key('new-vote'),
          onPressed: () async {
            if (await openScreen<Object?>(context, ProposeScreen(groupId: groupId)) != null) await reload();
          }, child: const Text('Ask the group to decide'))),
        if (votes.isEmpty) const EmptyNote(title: 'No votes yet',
          text: 'One member, one vote; people only. Nobody sees how a vote stands before it ends.'),
        for (final p in votes) ProposalPanel(proposal: p, proposer: names[p.proposerId], mine: p.proposerId == me,
          onVoted: reload),
      ]);
    });
}

/// One vote: what it is about, the three choices while it is open, and the result after.
class ProposalPanel extends StatelessWidget {
  const ProposalPanel({super.key, required this.proposal, required this.onVoted, this.proposer, this.mine = false});

  final Proposal proposal;
  final String? proposer;
  final bool mine;
  final Future<void> Function() onVoted;

  static const _choices = {'yes': 'Yes', 'no': 'No', 'abstain': 'Abstain'};

  Future<void> _vote(BuildContext context, String choice) async {
    final api = AgoraScope.of(context).agora.governance;
    final done = await confirmAndRun(context, title: 'Vote "${_choices[choice]!.toLowerCase()}"?',
      body: 'A vote cannot be changed afterwards.', action: 'Vote ${_choices[choice]!.toLowerCase()}',
      run: () => api.vote(proposal.id, choice));
    if (!done || !context.mounted) return;
    showAgoraSnack(context, 'Your vote is in.');
    await onVoted();
  }

  @override
  Widget build(BuildContext context) {
    final p = proposal, t = p.tally;
    return Panel(title: p.title, children: [
      Tags([Tag(p.statusWords, strong: p.open), Tag(p.kindWords)]),
      Quiet([if (proposer != null) 'Asked by $proposer', if (p.closesAt != null)
        p.open ? 'open until ${dayTimeText(context, p.closesAt)}' : 'ended ${agoWords(p.closesAt)}'].join(' · ')),
      if (t != null) Text('Yes ${t.yes} · No ${t.no} · Abstained ${t.abstain} · of ${t.eligible} members'),
      if (p.failed) const Notice('The vote passed, but the change could not be made. An admin can do it by hand.'),
      if (p.myVote case final mine?) Text('You voted: ${_choices[mine]?.toLowerCase() ?? mine}')
      else if (p.open) Buttons([for (final MapEntry(key: id, value: name) in _choices.entries)
        OutlinedButton(key: Key('vote-$id-${p.id}'), onPressed: () => _vote(context, id),
          child: Text(name, semanticsLabel: 'Vote $name on: ${p.title}'))]),
      ReportContent('governance:proposal', p.id, 'this proposal', mine: mine),
    ]);
  }
}

/// Opens a vote: a decision in words, or to admit somebody the member is connected with.
class ProposeScreen extends StatefulWidget {
  const ProposeScreen({super.key, required this.groupId});

  final String groupId;

  @override
  State<ProposeScreen> createState() => _ProposeScreenState();
}

class _ProposeScreenState extends State<ProposeScreen> {
  final _title = TextEditingController();
  String _action = 'custom';
  PersonRow? _person;

  @override
  void dispose() {
    _title.dispose();
    super.dispose();
  }

  Future<void> _pick() async {
    final s = AgoraScope.of(context);
    final person = await chooseOne<PersonRow>(context, title: 'Who should join?',
      intro: 'One of your connections. If the vote passes, they get an invitation.',
      load: () async {
        final (all, members) = await (s.agora.groupAdmin.connections(), s.agora.groupMembers(widget.groupId)).wait;
        final inside = {for (final m in members) m.userId};
        return [for (final c in all) if (!inside.contains(c.userId)) c];
      },
      label: (c) => c.displayName, empty: 'None of your connections is outside this group.');
    if (person != null && mounted) setState(() => _person = person);
  }

  @override
  Widget build(BuildContext context) => FormPage(title: 'Ask the group to decide', action: 'Open the vote',
    dirty: () => _title.text.trim().isNotEmpty || _person != null,
    check: () => _action == 'admit_member' && _person == null ? 'Choose who should join.'
      : _action == 'custom' && _title.text.trim().isEmpty ? 'Write what the group should decide.' : null,
    run: () async {
      final admit = _action == 'admit_member';
      await AgoraScope.of(context).agora.governance.propose(widget.groupId, action: _action,
        payload: {if (admit) 'user_id': _person!.userId},
        title: admit ? 'Admit ${_person!.displayName}' : _title.text.trim());
      return true;
    },
    children: [
      const Text('Everyone in the group is told, and the vote runs under the group\'s rules.'),
      Choice<String>(label: 'What kind of decision?', value: _action,
        options: const {'custom': 'A decision in words', 'admit_member': 'Admit a new member'},
        helper: _action == 'custom' ? 'It is recorded; Agora changes nothing by itself.' : null,
        onChanged: (v) => setState(() => _action = v)),
      if (_action == 'custom') Field(label: 'What should we decide?', controller: _title, maxLength: 300, lines: 2)
      else ListTile(contentPadding: EdgeInsets.zero, key: const Key('pick-person'),
        title: Text(_person?.displayName ?? 'Choose a person'), trailing: const Icon(Icons.chevron_right), onTap: _pick),
    ]);
}
