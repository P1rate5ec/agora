/// Settle It: the member's disagreements (the ones waiting for them first) and starting one with a person they
/// already know, chosen by name.
library;

import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../services.dart';
import '../widgets/loader.dart';
import 'api/settleit_api.dart';
import 'settle_detail.dart';
import 'widgets.dart';

SettleApi settleApi(BuildContext context) => SettleApi(AgoraScope.of(context).agora.http);

const settleStatus = {'invited': 'Invitation sent', 'negotiating': 'Agreeing the test',
  'sealed': 'Test sealed: choose who runs it', 'lab_pending': 'Waiting for the runner', 'running': 'Test running',
  'resulted': 'Result recorded', 'declined': 'Declined', 'withdrawn': 'Withdrawn',
  'expired': 'Lapsed without an answer', 'cancelled': 'Cancelled'};
const settleClosed = {'declined', 'withdrawn', 'expired', 'cancelled'};

/// Who has to act, from this member's side.
String turnText(Dispute d) {
  if (settleClosed.contains(d.status)) return 'Closed';
  return switch (d.turn) {
    'you' => 'Your turn',
    'either' => 'Either of you can go next',
    'runner' => 'Waiting for ${d.names['runner'] ?? 'the runner'}',
    'other' => 'Waiting for ${d.names[d.them] ?? 'the other side'}',
    _ => 'Nothing is waiting',
  };
}

class SettleListScreen extends StatefulWidget {
  const SettleListScreen({super.key});

  @override
  State<SettleListScreen> createState() => _SettleListScreenState();
}

class _SettleListScreenState extends State<SettleListScreen> {
  int _version = 0;

  @override
  Widget build(BuildContext context) => ModuleGate(feature: Feature.settleit, title: 'Settle It', child: Builder(
    builder: (context) => Scaffold(
      appBar: AppBar(title: const Text('Settle It')),
      floatingActionButton: FloatingActionButton.extended(icon: const Icon(Icons.add), label: const Text('Start'),
        onPressed: () async {
          await push(context, const NewDisputeScreen());
          if (mounted) setState(() => _version++);
        }),
      body: LoadList<List<Dispute>>(key: ValueKey(_version), load: settleApi(context).list,
        builder: (context, all, reload) {
          bool mine(Dispute d) => d.turn == 'you' && !settleClosed.contains(d.status);
          final items = [...all.where(mine), ...all.where((d) => !mine(d))];
          return [
            const Muted('You each write what you think and what would change your mind, agree one test before '
              'anyone sees the result, then record what happened.'),
            if (items.isEmpty) const Padding(padding: EdgeInsets.all(24),
              child: Text('Nothing to settle yet.', textAlign: TextAlign.center)),
            for (final d in items) OpenRow(title: d.topic,
              lines: [d.you == 'runner' ? '${d.names['A']} and ${d.names['B']} · you run the test'
                : 'With ${d.names[d.them]}', settleStatus[d.status] ?? d.status],
              tags: [Tag(turnText(d), strong: mine(d))],
              onTap: () async {
                await push(context, DisputeScreen(disputeId: d.id));
                await reload();
              }),
          ];
        }))));
}

class NewDisputeScreen extends StatelessWidget {
  const NewDisputeScreen({super.key});

  /// The people the member already knows, by name: connections and members of their groups.
  static Future<Map<String, String>> _people(AgoraServices s) async {
    final me = (await s.agora.me()).userId;
    final names = <String, String>{for (final c in await s.agora.groupAdmin.connections()) c.userId: c.displayName};
    for (final g in (await s.agora.myGroups()).take(20)) {
      try {
        for (final m in await s.agora.groupMembers(g.id)) {
          if (!m.isAgent && m.displayName.isNotEmpty) names[m.userId] = m.displayName;
        }
      } on Object catch (_) {
        // One group that cannot be read does not hide everyone else.
      }
    }
    names.remove(me);
    return Map.fromEntries(names.entries.toList()..sort((a, b) => a.value.compareTo(b.value)));
  }

  @override
  Widget build(BuildContext context) => ModuleGate(feature: Feature.settleit, title: 'Settle a disagreement',
    child: Builder(builder: (context) => Scaffold(appBar: AppBar(title: const Text('Settle a disagreement')),
      body: AgoraLoader<Map<String, String>>(load: () => _people(AgoraScope.of(context)),
        builder: (context, people, _) => people.isEmpty
          ? emptyList('You can invite a connection or someone in one of your groups. Find people under Discover.')
          : _Start(people)))));
}

class _Start extends StatefulWidget {
  const _Start(this.people);

  final Map<String, String> people;

  @override
  State<_Start> createState() => _StartState();
}

class _StartState extends State<_Start> with Busy<_Start> {
  String? _who;
  final _topic = TextEditingController();

  @override
  void dispose() {
    _topic.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    Dispute? made;
    final ok = await act(() async => made = await settleApi(context).create(_who!, _topic.text.trim()),
      doing: 'send the invitation');
    if (ok && mounted) {
      await Navigator.of(context).pushReplacement(
        MaterialPageRoute<void>(builder: (_) => DisputeScreen(disputeId: made!.id)));
    }
  }

  @override
  Widget build(BuildContext context) => Body([
    const Muted('They get an invitation and have 14 days to answer. Only you two can see it.'),
    Choice<String>(label: 'With', value: _who, options: widget.people, onChanged: (v) => setState(() => _who = v)),
    field(_topic, 'What do you disagree about?', lines: 2, max: 300, key: const Key('dispute-topic'),
      onChanged: (_) => setState(() {})),
    Buttons([FilledButton(onPressed: busy || _who == null || _topic.text.trim().length < 3 ? null : _send,
      child: const Text('Send invitation'))]),
  ]);
}
