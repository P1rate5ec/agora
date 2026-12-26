import 'package:material_ui/material_ui.dart';

import '../api/questions.dart';
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'questions_community_manage.dart';
import 'questions_widgets.dart';
import '../theme.dart';

/// Community pieces of the Questions tab: the header above a community's list, its rules,
/// the admin menu on questions and posts, and the admins' ban list.

String membersLabel(int n) => '$n ${n == 1 ? 'member' : 'members'}';

/// Community rules, collapsed to a title until tapped. Plain text, never markup.
class CommunityRules extends StatelessWidget {
  const CommunityRules({super.key, required this.community, this.initiallyExpanded = false});

  final QuestionCommunity community;
  final bool initiallyExpanded;

  @override
  Widget build(BuildContext context) => ExpansionTile(
    key: Key('community-rules-${community.slug}'),
    tilePadding: EdgeInsets.zero,
    childrenPadding: const EdgeInsets.only(bottom: 8),
    expandedCrossAxisAlignment: CrossAxisAlignment.start,
    initiallyExpanded: initiallyExpanded,
    title: Text('Rules of ${community.label}', style: const TextStyle(fontWeight: FontWeight.w600)),
    children: [ReadText(community.rules)]);
}

/// Above a community's list: name, `a/<slug>`, description, members, Join/Leave, admin note, rules.
class CommunityHeader extends StatefulWidget {
  const CommunityHeader({super.key, required this.community, this.onChanged});

  final QuestionCommunity community;

  /// Joined or left (the rail reloads).
  final ValueChanged<QuestionCommunity>? onChanged;

  @override
  State<CommunityHeader> createState() => _CommunityHeaderState();
}

class _CommunityHeaderState extends State<CommunityHeader> {
  late QuestionCommunity _c = widget.community;
  bool _busy = false;

  @override
  void didUpdateWidget(CommunityHeader old) {
    super.didUpdateWidget(old);
    if (!identical(old.community, widget.community)) _c = widget.community;
  }

  Future<void> _toggle() async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      final r = await AgoraScope.of(context).agora.questions.joinCommunity(_c.slug, on: !_c.joined);
      if (!mounted) return;
      setState(() => _c = _c.copyWith(joined: r.joined, members: r.members));
      widget.onChanged?.call(_c);
    } catch (e) {
      if (mounted) await showQuestionsError(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final muted = TextStyle(color: theme.colorScheme.onSurfaceVariant, fontSize: AgoraBrand.readingSize);
    final c = _c;
    return Padding(
      key: Key('community-header-${c.slug}'),
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Row(children: [
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(c.name, style: theme.textTheme.titleMedium),
            Text('${c.label} · ${membersLabel(c.members)}', key: const Key('community-members'), style: muted),
          ])),
          if (c.joined)
            OutlinedButton(key: const Key('community-join'), onPressed: _busy ? null : _toggle,
              child: const Text('Leave'))
          else
            FilledButton(key: const Key('community-join'), onPressed: _busy ? null : _toggle,
              child: const Text('Join')),
        ]),
        if (c.description.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 6),
          child: Text(c.description)),
        if (c.isAdmin) Padding(padding: const EdgeInsets.only(top: 6), child: Wrap(
          crossAxisAlignment: WrapCrossAlignment.center, spacing: 4, children: [
          Icon(Icons.shield_outlined, size: 14, color: theme.colorScheme.primary),
          Text(c.role == 'owner' ? 'You are an admin (owner) of ${c.label}'
            : 'You are an admin of ${c.label}', key: const Key('community-admin-note'), style: muted),
          TextButton(key: const Key('community-manage'), onPressed: () => Navigator.of(context).push(
            MaterialPageRoute<void>(builder: (_) => ManageCommunityScreen(slug: c.slug, onChanged: (next) {
              if (mounted) setState(() => _c = next);
              widget.onChanged?.call(next);
            }))),
            child: const Text('Manage')),
          TextButton(key: const Key('community-bans'), onPressed: () => Navigator.of(context).push(
            MaterialPageRoute<void>(builder: (_) => CommunityBansScreen(community: c))),
            child: const Text('Bans')),
        ])),
        if (c.banned) Padding(padding: const EdgeInsets.only(top: 6), child: Text(
          'You can read ${c.label} but its admins have stopped you asking, answering and voting here.',
          style: muted)),
        if (c.rules.trim().isNotEmpty) CommunityRules(community: c),
        ReportContent('questions:community', c.id, 'this community', mine: c.isAdmin),
      ]));
  }
}

/// Admin actions on a question or post in [slug]: remove or restore, and ban its writer.
/// Only ever sends the post's id: admins never learn who wrote an anonymous post.
class CommunityAdminMenu extends StatelessWidget {
  const CommunityAdminMenu({super.key, required this.slug, required this.kind, required this.targetId,
    required this.removed, required this.onDone});

  final String slug;

  /// `question` or `post`.
  final String kind;
  final String targetId;

  /// The item is currently removed (offer Restore instead of Remove).
  final bool removed;

  /// Something changed; reload the page.
  final Future<void> Function() onDone;

  Future<void> _act(BuildContext context, String action) async {
    final api = AgoraScope.of(context).agora.questions;
    final what = kind == 'question' ? 'question' : 'post';
    try {
      switch (action) {
        case 'remove' || 'restore':
          final restore = action == 'restore';
          final reason = await reasonDialog(context,
            title: restore ? 'Restore this $what?' : 'Remove this $what from a/$slug?',
            body: restore ? null : 'Members stop seeing it. The writer sees it with your reason.',
            action: restore ? 'Restore' : 'Remove');
          if (reason == null || !context.mounted) return;
          await api.moderate(slug, kind: kind, targetId: targetId, removed: !restore, reason: reason);
          if (context.mounted) showAgoraSnack(context, restore ? 'Restored' : 'Removed');
          await onDone();
        case 'ban':
          final reason = await reasonDialog(context, title: 'Ban from a/$slug?',
            body: 'The writer of this $what can still read a/$slug but can no longer ask, answer or '
              'vote there. Anonymous writers stay anonymous to you.',
            action: 'Ban', maxLength: 300);
          if (reason == null || !context.mounted) return;
          await api.ban(slug, kind: kind, targetId: targetId, reason: reason);
          if (context.mounted) showAgoraSnack(context, 'Banned from a/$slug');
      }
    } catch (e) {
      if (context.mounted) await showQuestionsError(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => PopupMenuButton<String>(
    key: Key('admin-menu-$targetId'),
    tooltip: 'Community admin',
    icon: const Icon(Icons.shield_outlined, size: 18),
    onSelected: (a) => _act(context, a),
    itemBuilder: (_) => [
      PopupMenuItem(value: removed ? 'restore' : 'remove', child: Text(removed ? 'Restore' : 'Remove')),
      PopupMenuItem(value: 'ban', child: Text('Ban from a/$slug')),
    ]);
}

/// Admins: who is banned from a community (anonymous writers stay "Anonymous member"), with unban.
class CommunityBansScreen extends StatefulWidget {
  const CommunityBansScreen({super.key, required this.community});

  final QuestionCommunity community;

  @override
  State<CommunityBansScreen> createState() => _CommunityBansScreenState();
}

class _CommunityBansScreenState extends State<CommunityBansScreen> {
  Future<void> _unban(CommunityBan b, Future<void> Function() reload) async {
    final api = AgoraScope.of(context).agora.questions;
    final done = await confirmAndRun(context, title: 'Lift this ban?',
      body: '${b.displayName.isEmpty ? 'Member' : b.displayName} can post in ${widget.community.label} again.',
      action: 'Lift ban', run: () => api.unban(widget.community.slug, b.banId));
    if (!done || !mounted) return;
    showAgoraSnack(context, 'Ban lifted.');
    await reload();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text('Bans in ${widget.community.label}')),
    body: AgoraLoader<List<CommunityBan>>(
      load: () => AgoraScope.of(context).agora.questions.bans(widget.community.slug),
      builder: (context, items, reload) => items.isEmpty
        ? emptyList('Nobody is banned. Ban a writer from the menu on their post.')
        : ListView(children: [for (final b in items) ActionRow(
            title: Text(b.displayName.isEmpty ? 'Member' : b.displayName),
            subtitle: Text([if (b.reason.isNotEmpty) b.reason, agoWords(b.createdAt)].join(' · ')),
            actions: [TextButton(key: Key('unban-${b.banId}'), onPressed: () => _unban(b, reload),
              child: Text('Lift ban', semanticsLabel: 'Lift the ban on ${b.displayName}'))])])));
}
