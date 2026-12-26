import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'data_finder_api.dart';
import 'feature_forms.dart';
import 'feature_parts.dart';

const _status = {'pending': 'Waiting', 'revealed': 'Agreed', 'declined': 'Declined', 'withdrawn': 'Withdrawn',
  'expired': 'No answer', 'closed': 'Closed'};

/// Who Has This Data: find a group that holds the data you need, without either side being named first.
class DataFinderScreen extends StatelessWidget {
  const DataFinderScreen({super.key, this.initialTab = 0, this.groupId});

  static const requestsTab = 1, groupTab = 2;

  final int initialTab;

  /// The group whose requests are shown first in the last tab.
  final String? groupId;

  @override
  Widget build(BuildContext context) => ToolTabs(title: 'Who Has This Data', initial: initialTab, tabs: [
    ('Search', const _Search()), ('My requests', const _MyRequests()), ('My groups', _GroupInbox(initial: groupId))]);
}

class _DatasetLines extends StatelessWidget {
  const _DatasetLines(this.dataset);

  final Dataset dataset;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    Quiet(dataset.about), if (dataset.details.isNotEmpty) Quiet('Details: ${dataset.details.join(', ')}')]);
}

class _Search extends StatefulWidget {
  const _Search();

  @override
  State<_Search> createState() => _SearchState();
}

class _SearchState extends State<_Search> with AutomaticKeepAliveClientMixin {
  final _text = TextEditingController(), _modality = TextEditingController(), _organism = TextEditingController();
  DataSearch? _found;
  final _asked = <String>{};
  String? _problem;

  /// A search is counted and its results change: they stay while the other tabs are looked at.
  @override
  bool get wantKeepAlive => true;

  @override
  void dispose() {
    for (final c in [_text, _modality, _organism]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _search() async {
    if (_text.text.trim().length < 3) {
      setState(() => _problem = 'Describe what you need in a few words.');
      return;
    }
    FocusScope.of(context).unfocus();
    try {
      final found = await AgoraScope.of(context).features.dataFinder.search(_text.text.trim(),
        modality: _modality.text.trim(), organism: _organism.text.trim());
      if (mounted) setState(() { _found = found; _problem = null; _asked.clear(); });
    } catch (e) {
      if (mounted) setState(() => _problem = friendlyError(e));
    }
  }

  Future<void> _ask(Dataset d) async {
    final api = AgoraScope.of(context).features.dataFinder;
    final sent = await writeText(context, title: 'Ask the group', label: 'Your message', action: 'Send request',
      maxLength: 2000, intro: '${d.name}\n\nThey see your message and your research fields, not your name. If they agree, '
        'you both see who the other is and a private conversation opens.', run: (text) => api.ask(d.ref, text));
    if (!sent || !mounted) return;
    setState(() => _asked.add(d.ref));
    showAgoraSnack(context, 'Request sent. You are told when they answer.');
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final found = _found;
    return ListView(padding: const EdgeInsets.symmetric(vertical: 8), children: [
      Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Field(label: 'What data do you need?', controller: _text, maxLength: 2000, lines: 2),
          Field(label: 'Kind of data (optional)', controller: _modality, maxLength: 100),
          Field(label: 'Organism or material (optional)', controller: _organism, maxLength: 100),
          if (_problem != null) Padding(padding: const EdgeInsets.only(top: 8), child: ProblemText(_problem!)),
          const SizedBox(height: 8),
          BusyButton('Search', busyLabel: 'Searching…', look: ButtonLook.filled, onPressed: _search),
          const Quiet('No group is named and no data is here, only short descriptions. Searches per day are limited.'),
        ])),
      if (found != null) ...[
        if (found.datasets.isEmpty) const EmptyNote(title: 'Nothing found', text: 'Try broader words, or check back later.')
        else Semantics(liveRegion: true, child: SectionTitle(countOf(found.datasets.length, 'dataset', 'datasets'))),
        for (final d in found.datasets) Panel(title: d.name, children: [
          _DatasetLines(d),
          if (_asked.contains(d.ref)) const Tags([Tag('Request sent')])
          else Buttons([FilledButton(onPressed: () => _ask(d), child: const Text('Ask this group'))]),
        ]),
        if (found.limited) const Padding(padding: EdgeInsets.symmetric(horizontal: 12),
          child: Notice('You have been shown as many different datasets as one week allows.')),
      ],
    ]);
  }
}

class _MyRequests extends StatelessWidget {
  const _MyRequests();

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).features.dataFinder;
    return PagedList<DataRequest>(load: api.mine, idOf: (r) => r.id,
      empty: const EmptyNote(title: 'No requests yet', text: 'Search for data, then ask the group that holds it.'),
      item: (context, r, reload) => Panel(title: r.dataset?.name ?? 'A dataset', children: [
        if (r.dataset != null) _DatasetLines(r.dataset!),
        Tags([Tag(_status[r.status] ?? 'Closed', strong: r.status == 'revealed')]),
        Quiet('Asked ${agoWords(r.createdAt)}'),
        Words(r.message),
        if (r.groupName != null) Text('Held by ${r.groupName}'),
        Buttons([
          if (r.chatGroupId != null) FilledButton(onPressed: () => openGroupChat(context, r.chatGroupId!),
            child: const Text('Open the conversation')),
          if (r.canWithdraw) TextButton(child: const Text('Withdraw'), onPressed: () async {
            if (await confirmAndRun(context, title: 'Withdraw this request?',
                body: 'If you ask again, they are not told a second time.', action: 'Withdraw', danger: true,
                run: () => api.withdraw(r.id))) {
              await reload();
            }
          }),
        ]),
      ]));
  }
}

/// Requests to the member's groups. Data is listed by a group, never by a private chat.
class _GroupInbox extends StatefulWidget {
  const _GroupInbox({this.initial});

  final String? initial;

  @override
  State<_GroupInbox> createState() => _GroupInboxState();
}

class _GroupInboxState extends State<_GroupInbox> {
  late String? _picked = widget.initial;

  @override
  Widget build(BuildContext context) {
    final s = AgoraScope.of(context);
    return AgoraLoader<List<AgoraGroup>>(
      load: () async => [for (final g in await s.agora.myGroups())
        if (!const {'discuss', 'datafinder_conversation', 'interview'}.contains(g.kind)) g],
      builder: (context, groups, _) {
        if (groups.isEmpty) return emptyList('Data is listed by a group. Join or start one first.');
        final id = groups.any((g) => g.id == _picked) ? _picked! : groups.first.id;
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: Choice<String>(label: 'Group', value: id,
            options: {for (final g in groups) g.id: g.name}, onChanged: (v) => setState(() => _picked = v))),
          Expanded(child: _Inbox(key: ValueKey(id), groupId: id)),
        ]);
      });
  }
}

class _Inbox extends StatelessWidget {
  const _Inbox({super.key, required this.groupId});

  final String groupId;

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).features.dataFinder;
    return PagedList<DataRequest>(load: (offset) => api.inbox(groupId, offset), idOf: (r) => r.id,
      empty: const EmptyNote(title: 'No requests yet', text: 'When somebody asks for data this group lists, it shows here.'),
      footer: const [Padding(padding: EdgeInsets.symmetric(horizontal: 16), child: WebNote(
        "Describing and removing the datasets a group lists is done on Agora's website.", path: '/who-has-this-data',
        action: 'Open it on the web'))],
      item: (context, r, reload) {
        Future<void> decide(bool yes, String title, String body, String action, String done) async {
          var state = '';
          if (await confirmAndRun(context, title: title, body: body, action: action, danger: !yes,
              run: () async => state = await api.decide(r.id, reveal: yes)) && context.mounted) {
            showAgoraSnack(context, state == 'closed' ? 'This request is closed, so nobody was named.' : done);
            await reload();
          }
        }
        return Panel(title: r.dataset?.name ?? 'A dataset', children: [
          if (r.dataset != null) _DatasetLines(r.dataset!),
          Tags([Tag(_status[r.status] ?? 'Closed', strong: r.canDecide)]),
          Quiet('Asked ${agoWords(r.createdAt)}'),
          if (r.searcherId != null) PersonRowTile(userId: r.searcherId!, name: r.searcherName, subtitle: 'Asked for this data')
          else Quiet('From a researcher${r.searcherFields.isEmpty ? '' : ' working in ${r.searcherFields.join(', ')}'}. '
            'Their name is shown only if you agree.'),
          Words(r.message),
          if (r.status == 'pending' && !r.canDecide)
            const Quiet('A group admin or the person who listed this data decides.'),
          Buttons([
            if (r.canDecide) ...[
              FilledButton(child: const Text('Agree to talk'), onPressed: () => decide(true, 'Agree to talk?',
                "They will see your group's name, you will see theirs, and a private conversation opens.",
                'Name our group', 'Conversation opened.')),
              OutlinedButton(child: const Text('Decline'), onPressed: () => decide(false, 'Decline this request?',
                'They will not learn who you are.', 'Decline', 'Declined.')),
            ],
            if (r.chatGroupId != null) FilledButton(onPressed: () => openGroupChat(context, r.chatGroupId!),
              child: const Text('Open the conversation')),
          ]),
          if (r.message.isNotEmpty) ReportContent('datafinder:request', r.id, 'this request'),
        ]);
      });
  }
}
