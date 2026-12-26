import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:share_plus/share_plus.dart';

import '../api/group_admin.dart';
import '../api/json_http.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'groups.dart';
import 'support.dart' show agoraWebUrl, webPage;

const _uses = [1, 5, 10, 25, 50];
const _expiry = {24: '1 day', 24 * 7: '7 days', 24 * 30: '30 days'};
const _status = {'active': 'Active', 'revoked': 'Revoked', 'expired': 'Expired', 'used_up': 'Used up'};

/// What an invite link is shared as: its web address, or just the code when this build has no website set (the
/// code works in "Join with a link" on any phone).
String inviteText(InviteLink l, {String base = agoraWebUrl}) =>
  webPage(l.path.isEmpty ? '/join/${l.token}' : l.path, base: base)?.toString() ?? l.token;

Future<void> shareText(BuildContext context, String text) async {
  final box = context.findRenderObject() as RenderBox?;
  try {
    await SharePlus.instance.share(ShareParams(text: text,
      sharePositionOrigin: box == null ? null : box.localToGlobal(Offset.zero) & box.size));
  } catch (_) {
    if (context.mounted) showAgoraSnack(context, 'Could not open sharing. Copy it instead.');
  }
}

/// Manage group > Invite links: expiring, limited-use links that let people straight in, until revoked.
class InviteLinksScreen extends StatefulWidget {
  const InviteLinksScreen({super.key, required this.groupId, this.webBase = agoraWebUrl});

  final String groupId;
  final String webBase;

  @override
  State<InviteLinksScreen> createState() => _InviteLinksScreenState();
}

class _InviteLinksScreenState extends State<InviteLinksScreen> {
  int _maxUses = 1;
  int _hours = 24 * 7;
  bool _busy = false;

  Future<void> _create(Future<void> Function() reload) async {
    setState(() => _busy = true);
    try {
      await AgoraScope.of(context).agora.groupAdmin.createLink(widget.groupId, maxUses: _maxUses, hours: _hours);
      if (mounted) showAgoraSnack(context, 'Invite link created. Send it to the people you want in the group.');
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: 'create the link');
    }
    await reload();
    if (mounted) setState(() => _busy = false);
  }

  Future<void> _revoke(InviteLink l, Future<void> Function() reload) async {
    final done = await confirmAndRun(context, title: 'Revoke this link?',
      body: 'It stops working at once. People who already joined stay in the group.', action: 'Revoke', danger: true,
      run: () => AgoraScope.of(context).agora.groupAdmin.revokeLink(widget.groupId, l.id));
    if (!done) return;
    if (mounted) showAgoraSnack(context, 'Link revoked. It no longer works.');
    await reload();
  }

  Widget _link(InviteLink l, int i, Future<void> Function() reload) {
    final text = inviteText(l, base: widget.webBase);
    final max = l.maxUses;
    final used = max == null ? '${l.uses} used' : '${l.uses} of $max ${max == 1 ? 'use' : 'uses'}';
    return ActionRow(key: Key('link-${l.id}'), below: true,
      title: Text(_status[l.status] ?? l.status),
      subtitle: Text(['$used · expires ${dayText(l.expiresAt)}', if (l.active) text].join('\n')),
      actions: !l.active ? const [] : [
        FilledButton(key: Key('link-share-${l.id}'), onPressed: () => shareText(context, text),
          child: Text('Share', semanticsLabel: 'Share invite link $i')),
        OutlinedButton(key: Key('link-copy-${l.id}'), onPressed: () async {
          await Clipboard.setData(ClipboardData(text: text));
          if (mounted) showAgoraSnack(context, 'Link copied');
        }, child: Text('Copy', semanticsLabel: 'Copy invite link $i')),
        TextButton(key: Key('link-revoke-${l.id}'), onPressed: () => _revoke(l, reload),
          child: Text('Revoke', semanticsLabel: 'Revoke invite link $i')),
      ]);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Invite links')),
    body: AgoraLoader<List<InviteLink>>(
      load: () => AgoraScope.of(context).agora.groupAdmin.links(widget.groupId),
      builder: (context, links, reload) => ListView(padding: const EdgeInsets.only(bottom: 32), children: [
        const HelpText('Anyone who opens an active link joins the group straight away, so send it only to people you '
          'want in. Links expire, can be single use, and you can revoke them at any time.',
          padding: EdgeInsets.fromLTRB(16, 16, 16, 8)),
        Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            DropdownButtonFormField<int>(key: const Key('link-uses'), isExpanded: true, initialValue: _maxUses,
              decoration: const InputDecoration(labelText: 'Uses'),
              items: [for (final u in _uses) DropdownMenuItem(value: u,
                child: Text(u == 1 ? 'Single use' : 'Up to $u people'))],
              onChanged: (v) => _maxUses = v ?? _maxUses),
            const SizedBox(height: 8),
            DropdownButtonFormField<int>(key: const Key('link-expiry'), isExpanded: true, initialValue: _hours,
              decoration: const InputDecoration(labelText: 'Expires after'),
              items: [for (final e in _expiry.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
              onChanged: (v) => _hours = v ?? _hours),
            const SizedBox(height: 12),
            FilledButton(key: const Key('link-create'), onPressed: _busy ? null : () => _create(reload),
              child: Text(_busy ? 'Creating…' : 'Create link')),
          ])),
        const SectionTitle('Links'),
        if (links.isEmpty) const HelpText('No invite links yet.'),
        for (final (i, l) in links.indexed) _link(l, i + 1, reload),
      ])));
}

/// What someone pasted into "Join with a link" (web: lib/groupLink.ts): an invite token, a group's id, or neither.
({String? token, String? groupId}) parseGroupLink(String input) {
  var s = input.trim();
  final m = RegExp(r'/(?:join|chats)/([^/?#\s]+)').firstMatch(s);
  if (m != null) {
    try {
      s = Uri.decodeComponent(m[1]!);
    } on ArgumentError {
      s = m[1]!;
    }
  }
  if (RegExp(r'^[A-Za-z0-9_-]{2,64}\.[A-Za-z0-9_-]{16,64}$').hasMatch(s)) return (token: s, groupId: null);
  if (RegExp(r'^(?:[0-9a-fA-F]{32}|[a-z]{1,8}_[A-Za-z0-9_-]{2,64})$').hasMatch(s)) return (token: null, groupId: s);
  return (token: null, groupId: null);
}

const linkProblems = {
  'expired': 'This invite link has expired. Ask the person who sent it for a new one.',
  'revoked': 'This invite link was turned off by a group admin. Ask for a new one.',
  'used_up': 'This invite link has already been used. Ask the person who sent it for a new one.',
  'not_allowed': 'You cannot join this group.',
};

const membershipHelp = {
  'member': 'You are in this group.',
  'invited': 'You have an invitation to this group. Accept or decline it on the Groups screen.',
  'pending': 'You asked to join. A group admin will answer.',
  'requested': 'You asked to join. A group admin will answer.',
  'removed': 'An admin removed you from this group. Only an admin can invite you back.',
  'banned': 'You cannot join this group.',
};

/// Groups > Join with a link: paste what someone sent, see the group, then join (or ask to).
class JoinByLinkScreen extends StatefulWidget {
  const JoinByLinkScreen({super.key, this.link});

  /// A link that opened the app: looked up at once.
  final String? link;

  @override
  State<JoinByLinkScreen> createState() => _JoinByLinkScreenState();
}

class _JoinByLinkScreenState extends State<JoinByLinkScreen> {
  late final _link = TextEditingController(text: widget.link);
  bool _looked = false;
  JoinPreview? _preview;
  String? _token;
  String? _problem;
  bool _busy = false;

  @override
  void dispose() {
    _link.dispose();
    super.dispose();
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (widget.link != null && !_looked) _look();
    _looked = true;
  }

  Future<void> _guard(Future<void> Function() call) async {
    setState(() { _busy = true; _problem = null; });
    try {
      await call();
    } catch (e) {
      _problem = e is AgoraApiException && e.statusCode == 404
        ? 'This invite link does not work. Check that you copied the whole link, or ask for a new one.'
        : friendlyError(e);
    }
    if (mounted) setState(() => _busy = false);
  }

  Future<void> _look() => _guard(() async {
    final ref = parseGroupLink(_link.text);
    _preview = null;
    _token = ref.token;
    final api = AgoraScope.of(context).agora.groupAdmin;
    if (ref.token != null) {
      _preview = await api.linkPreview(ref.token!);
    } else if (ref.groupId != null) {
      _preview = await api.groupPreview(ref.groupId!);
    } else {
      _problem = 'That is not an Agora invite link. Paste the whole link.';
    }
  });

  Future<void> _join(JoinPreview p) => _guard(() async {
    final api = AgoraScope.of(context).agora;
    final nav = Navigator.of(context);
    if (_token != null) {
      final id = await api.groupAdmin.acceptLink(_token!);
      if (nav.mounted) {
        await nav.pushReplacement(MaterialPageRoute<void>(
          builder: (_) => GroupDetailScreen(groupId: id.isEmpty ? p.groupId! : id)));
      }
      return;
    }
    await api.care.requestToJoin(p.groupId!);
    if (mounted) {
      showAgoraSnack(context, 'Request sent. The admins will decide.');
      nav.pop();
    }
  });

  @override
  Widget build(BuildContext context) {
    final p = _preview;
    return Scaffold(
      appBar: AppBar(title: const Text('Join with a link')),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        TextField(key: const Key('join-link'), controller: _link, autocorrect: false, keyboardType: TextInputType.url,
          onSubmitted: (_) => _busy ? null : _look(),
          decoration: const InputDecoration(labelText: 'Invite link',
            helperText: 'Paste the link someone sent you.', helperMaxLines: 3)),
        const SizedBox(height: 12),
        FilledButton(key: const Key('join-look'), onPressed: _busy ? null : _look,
          child: Text(_busy && p == null ? 'Looking…' : 'See the group')),
        if (_problem != null) Padding(padding: const EdgeInsets.only(top: 16), child: ProblemText(_problem!)),
        if (p != null) ..._card(context, p),
      ]));
  }

  List<Widget> _card(BuildContext context, JoinPreview p) {
    final theme = Theme.of(context).textTheme;
    if (!p.canJoin) {
      return [const SizedBox(height: 16), ProblemText(linkProblems[p.status] ?? linkProblems['revoked']!)];
    }
    final member = p.myState == 'member';
    // Only an invite link lets a removed person back in (the server decides); asking is closed to them.
    final blocked = p.myState == 'banned' || (_token == null && p.myState != 'none' && !member);
    return [
      const SizedBox(height: 20),
      Semantics(header: true, child: Text(p.name, style: theme.titleLarge)),
      Text('${p.memberCount} ${p.memberCount == 1 ? 'member' : 'members'}', style: theme.bodySmall),
      if (p.description.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8), child: Text(p.description)),
      const SizedBox(height: 12),
      if (membershipHelp[p.myState] case final String help) Text(help),
      if (member) FilledButton(key: const Key('join-open'), onPressed: () => Navigator.of(context).pushReplacement(
          MaterialPageRoute<void>(builder: (_) => GroupDetailScreen(groupId: p.groupId!))),
        child: const Text('Open the group'))
      else if (!blocked) ...[
        Text(_token == null ? 'Ask to join, and a group admin will answer.'
          : 'You were invited with a link. Joining adds you to the group and its chat, where members can see your '
            'name. Group chat is not end-to-end encrypted. You can leave at any time.'),
        const SizedBox(height: 12),
        FilledButton(key: const Key('join-go'), onPressed: _busy ? null : () => _join(p),
          child: Text(_token == null ? 'Ask to join' : 'Join ${p.name}')),
      ],
      if (!member) ReportContent('groups:group', p.groupId, p.name),
    ];
  }
}
