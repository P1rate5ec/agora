/// One tickle: the premise, the canon with its branches and earlier wordings, open proposals with the group's
/// vote, and (for "Is sci-fi becoming real?") the reality meter.
library;

import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'api/tickles_api.dart';
import 'tickle_proposals.dart';
import 'tickle_reality.dart';
import 'tickles_list.dart';
import 'widgets.dart';

typedef TickleData = (Tickle, List<Proposal>, int?);

class TickleScreen extends StatelessWidget {
  const TickleScreen({super.key, required this.tickleId});

  final String tickleId;

  @override
  Widget build(BuildContext context) => ModuleGate(feature: Feature.tickles, title: 'Tickle', child: Builder(
    builder: (context) => Scaffold(appBar: AppBar(title: const Text('Tickle')),
      body: AgoraLoader<TickleData>(load: () async {
        final api = ticklesApi(context);
        final t = await api.get(tickleId);
        final (props, next) = await api.proposals(tickleId);
        return (t, props, next);
      }, builder: (context, data, reload) => _Detail(data: data, reload: reload)))));
}

class _Detail extends StatefulWidget {
  const _Detail({required this.data, required this.reload});

  final TickleData data;
  final Future<void> Function() reload;

  @override
  State<_Detail> createState() => _DetailState();
}

class _DetailState extends State<_Detail> with Busy<_Detail> {
  /// Pages of proposals loaded after the first; a reload starts again from the first.
  final List<Proposal> _more = [];
  late int? _next = widget.data.$3;

  /// Pages of the canon loaded after the first.
  final List<CanonEntry> _canonMore = [];
  late int? _canonNext = widget.data.$1.canonNext;

  @override
  void didUpdateWidget(_Detail old) {
    super.didUpdateWidget(old);
    if (!identical(old.data, widget.data)) {
      _more.clear();
      _next = widget.data.$3;
      _canonMore.clear();
      _canonNext = widget.data.$1.canonNext;
    }
  }

  Future<void> _loadMore() => act(() async {
    final (page, next) = await ticklesApi(context).proposals(widget.data.$1.id, offset: _next!);
    _more.addAll(page);
    _next = next;
  }, doing: 'load more');

  Future<void> _moreCanon() => act(() async {
    final (page, next) = await ticklesApi(context).canon(widget.data.$1.id, _canonNext!);
    _canonMore.addAll(page);
    _canonNext = next;
  }, doing: 'load more');

  @override
  Widget build(BuildContext context) {
    final (t, first, _) = widget.data;
    final canon = [...t.canon, ..._canonMore];
    final all = [...first, ..._more];
    final open = [for (final p in all) if (p.status == 'open') p];
    final closed = [for (final p in all) if (p.status != 'open') p];
    final reload = widget.reload;
    final byBranch = <String?, List<CanonEntry>>{null: []};
    for (final b in t.branches) {
      byBranch[b.id] = [];
    }
    for (final c in canon) {
      (byBranch[c.branchId] ??= []).add(c);
    }
    return Body([
      Semantics(header: true, child: Text(t.title, style: Theme.of(context).textTheme.titleLarge)),
      if (t.premise.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8), child: Text(t.premise)),
      Padding(padding: const EdgeInsets.only(top: 8), child: Wrap(spacing: 6, runSpacing: 4, children: [
        Tag(t.kindLabel), Tag(t.visibility == 'public' ? 'Public' : 'Group only'),
        if (t.groupName != null) Tag(t.groupName!)])),
      if (t.archived) const Note('This tickle is archived. It can be read but not changed.'),
      Muted('${t.threshold} yes votes needed, and more yes than no (${t.memberCount} voting members).'),
      Buttons([
        if (!t.archived) FilledButton(onPressed: () => propose(context, t, reload), child: const Text('Propose')),
        TextButton(onPressed: () => _report(context, 'tickle', t.id), child: const Text('Report tickle')),
      ]),
      const Heading('Canon'),
      if (canon.isEmpty) const Muted('Nothing is canon yet. Propose the first line; the group votes on it.'),
      for (final c in byBranch[null]!) _entry(context, t, c),
      for (final b in t.branches) ...[
        Heading('Branch: ${b.name.isEmpty ? 'unnamed' : b.name}'),
        Muted(_forkPoint(canon, b)),
        for (final c in byBranch[b.id]!) _entry(context, t, c),
        if (!t.archived) Buttons([OutlinedButton(onPressed: () => propose(context, t, reload, branch: b),
          child: const Text('Continue this branch'))]),
      ],
      if (_canonNext != null) Buttons([TextButton(onPressed: busy ? null : _moreCanon,
        child: Text('Load more of the canon (${canon.length} of ${t.canonTotal})'))]),
      const Heading('Open proposals'),
      if (open.isEmpty) const Muted('No proposals are waiting for votes.'),
      for (final p in open) ProposalBox(key: ValueKey(p.id), proposal: p, reload: reload),
      if (closed.isNotEmpty) ExpansionTile(tilePadding: EdgeInsets.zero, title: Text('Closed proposals (${closed.length})'),
        children: [for (final p in closed) ProposalBox(key: ValueKey(p.id), proposal: p, reload: reload)]),
      if (_next != null) Buttons([TextButton(onPressed: busy ? null : _loadMore,
        child: const Text('Load more proposals'))]),
      if (t.kind == 'scifi_real') RealitySection(tickle: t, reload: reload),
    ]);
  }

  String _forkPoint(List<CanonEntry> canon, TickleBranch b) {
    final from = canon.where((c) => c.id == b.fromCanonId);
    return from.isEmpty ? 'A fork of an earlier entry.' : 'Forks after entry ${from.first.position}.';
  }

  Future<void> _report(BuildContext context, String target, String id) {
    final api = ticklesApi(context);
    return reportDialog(context, reasons: reportReasons, send: (r, d) => api.report(target, id, r, d));
  }

  Widget _entry(BuildContext context, Tickle t, CanonEntry c) => Box(children: [
    ReadText('${c.position}. ${c.shown}'),
    if (!c.removed && !c.hidden) Muted([if (c.authorName != null) 'By ${c.authorName}',
      if (c.byAgent) 'Written by an AI agent'].join(' · ')),
    if (c.history.isNotEmpty && !c.removed && !c.hidden) ExpansionTile(tilePadding: EdgeInsets.zero,
      title: Text('Earlier wording (${c.history.length})'), expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
      children: [for (final (i, h) in c.history.indexed) Padding(padding: const EdgeInsets.only(bottom: 8),
        child: Text('Version ${i + 1}: ${h.isEmpty ? '(hidden)' : h}'))]),
    if (!c.removed && !c.hidden) Buttons([
      if (!t.archived) TextButton(onPressed: () => propose(context, t, widget.reload, rewrite: c),
        child: Text('Rewrite', semanticsLabel: 'Suggest a rewrite of entry ${c.position}')),
      if (!t.archived) TextButton(onPressed: () => propose(context, t, widget.reload, fork: c),
        child: Text('Fork here', semanticsLabel: 'Fork after entry ${c.position}')),
      TextButton(onPressed: () => _report(context, 'canon', c.id),
        child: Text('Report', semanticsLabel: 'Report entry ${c.position}')),
    ]),
  ]);
}
