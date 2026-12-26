/// Everything on an approved phone: what needs a decision first, then the conversations (web: SecureInbox.tsx).
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../widgets/agora_glyph.dart';
import '../../widgets/member_avatar.dart';
import '../api.dart';
import '../base.dart' show listNames;
import '../client.dart';
import '../errors.dart';
import '../models.dart';
import '../trust.dart' show ContactStatus;
import 'conversation.dart';
import 'devices.dart';
import 'held.dart';
import 'home.dart' show AboutSecureMessages;
import 'new_conversation.dart';
import 'parts.dart';
import 'settings.dart';

class InboxScreen extends StatefulWidget {
  const InboxScreen({super.key, required this.device, required this.config, this.note, required this.onRemoved});

  final SecureDevice device;
  final SecureConfig config;
  final String? note;

  /// Deletes the keys and messages from this phone.
  final Future<void> Function() onRemoved;

  @override
  State<InboxScreen> createState() => _InboxScreenState();
}

class _InboxScreenState extends State<InboxScreen> with SecureWork, WidgetsBindingObserver {
  late final List<String> _notes = [?widget.note];
  List<SecureGroup> _invites = const [];
  int _held = 0, _newDevices = 0;

  /// Why the last background check failed; said quietly, it is tried again by itself.
  String? _quiet;
  Timer? _timer;

  SecureDevice get _d => widget.device;
  bool get _removed => _d.state.deviceState == 'removed';

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _d.addListener(_countHeld);
    _timer = Timer.periodic(const Duration(seconds: 30), (_) => _background());
    unawaited(_countHeld());
    unawaited(_background());
  }

  @override
  void dispose() {
    _timer?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    _d.removeListener(_countHeld);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) unawaited(_background());
  }

  Future<void> _countHeld() async {
    if (_d.isGone) return;
    try {
      final n = (await _d.held()).length;
      if (mounted && n != _held) setState(() => _held = n);
    } on Object { /* the list itself says what is wrong */ }
  }

  void _say(String t) {
    if (mounted) setState(() => _notes..remove(t)..add(t));
  }

  Future<void> _check() async {
    final r = await _d.sync();
    if (!mounted || _d.isGone) return;
    if (r.rejected.isNotEmpty) {
      final who = listNames([for (final e in r.rejected.entries) '${count(e.value, 'message')} said to be from ${_d.name(e.key)}']);
      _say('Deleted unread because they failed the security checks: $who. If it keeps happening, ask them another way.');
    }
    if (r.waiting > 0) {
      _say('${count(r.waiting, 'more message is', 'more messages are')} waiting on Agora because too many are kept aside already. '
        'Decide about those first.');
    }
    final invites = await _d.invitations(), mine = await _d.myDevices();
    if (mounted) setState(() { _invites = invites; _newDevices = mine.where(needsYou).length; _quiet = null; });
  }

  Future<void> _background() async {
    if (_removed || _d.isGone) return;
    if (WidgetsBinding.instance.lifecycleState case final l? when l != AppLifecycleState.resumed) return;
    try {
      await _check();
    } on Object catch (e) {
      if (!mounted || _d.isGone) return;
      setState(() => _quiet = toSecureError(e).code == 'offline' ? 'No connection to Agora. What is here can still be read.'
        : 'Could not check for new messages just now. Trying again by itself.');
    }
  }

  void _open(String thread) => openPage<void>(context, ConversationScreen(device: _d, thread: thread, config: widget.config));

  Future<void> _new() async {
    final thread = await openPage<String>(context, NewConversationScreen(device: _d, maxGroup: widget.config.maxGroup));
    if (thread != null && mounted) _open(thread);
  }

  void _devices() => openPage<void>(context, DevicesScreen(device: _d, onRemovedThis: widget.onRemoved)).then((_) => _background());

  @override
  Widget build(BuildContext context) => SecurePage(device: _d, title: (_) => const Text('Secure messages'),
    actions: [PopupMenuButton<VoidCallback>(key: const Key('secure-menu'), tooltip: 'More', onSelected: (f) => f(), itemBuilder: (_) => [
      PopupMenuItem(value: _devices, child: const Text('My devices')),
      PopupMenuItem(value: () => openPage<void>(context, SecureSettingsScreen(device: _d, onErased: widget.onRemoved)), child: const Text('Backup and settings')),
      PopupMenuItem(value: () => openPage<void>(context, const AboutSecureMessages()), child: const Text('What this protects')),
    ])],
    fab: _removed ? null : FloatingActionButton.extended(key: const Key('secure-new'), onPressed: _new,
      icon: const AgoraGlyph('write'), label: const Text('New')),
    body: _body);

  Widget _body(BuildContext context) {
    final convs = _d.conversations(), backup = _d.state.backupAt, small = Theme.of(context).textTheme.bodySmall;
    return RefreshIndicator(onRefresh: () => _removed ? Future.value() : work(_check), child: ListView(
      physics: const AlwaysScrollableScrollPhysics(), padding: const EdgeInsets.only(bottom: 96), children: [
        if (_removed) NoticeBox(title: 'This phone was removed from your account', glyph: 'danger', strong: true, children: [
          const Text('You can read what is here, but not send or receive.'),
          Buttons([OutlinedButton(key: const Key('erase-removed'), onPressed: () => askThen(context, title: 'Delete everything here?',
            body: 'The keys and messages on this phone are deleted.', action: 'Delete', danger: true, run: widget.onRemoved),
            child: const Text('Delete from this phone'))]),
        ]),
        for (final n in _notes) NoticeBox(title: n, glyph: 'record', children: [
          TextButton(onPressed: () => setState(() => _notes.remove(n)), child: const Text('OK'))]),
        if (problem != null) Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 0), child: ProblemText(problem!.message))
        else if (_quiet != null && !_removed) HelpText(_quiet!, padding: const EdgeInsets.fromLTRB(16, 8, 16, 0)),
        if (_newDevices > 0) ListTile(key: const Key('secure-new-devices'), leading: AgoraGlyph('danger', color: warnColor(context)),
          title: Text(_newDevices == 1 ? 'A new device on your account' : '$_newDevices new devices on your account'),
          subtitle: const Text('Check that it is yours'), onTap: _devices),
        if (_held > 0) ListTile(key: const Key('secure-held'), leading: AgoraGlyph('caution', color: warnColor(context)),
          title: Text('${count(_held, 'message')} kept aside'), subtitle: const Text('Still locked: needs your decision'),
          onTap: () => openPage<void>(context, HeldScreen(device: _d, onOpen: (t) => _open(t)))),
        for (final g in _invites) _Invite(key: ValueKey(g.conv), device: _d, group: g, onDone: (thread) {
          setState(() => _invites = [for (final x in _invites) if (x.conv != g.conv) x]);
          if (thread != null) _open(thread);
        }),
        if (convs.isEmpty) const Padding(padding: EdgeInsets.all(32), child: Text('No secure conversations on this phone yet.', textAlign: TextAlign.center)),
        for (final c in convs) _Row(device: _d, c: c, onOpen: () => _open(c.thread)),
        Padding(padding: const EdgeInsets.all(16), child: Text(backup == null
          ? 'No backup yet: if you lose this phone, your messages are gone.' : 'Last backup ${dayOf(backup)}.', style: small)),
      ]));
  }
}

class _Row extends StatelessWidget {
  const _Row({required this.device, required this.c, required this.onOpen});

  final SecureDevice device;
  final Conversation c;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final title = device.title(c), p = c.preview;
    final alert = !c.left && (c.joining.isNotEmpty
      || c.members.any((u) => u != device.userId && device.contact(u).status == ContactStatus.changed));
    final unread = c.muted ? 0 : c.unread;
    final who = p == null ? '' : p.from == device.userId ? 'You: ' : c.group ? '${device.name(p.from)}: ' : '';
    final when = agoWords(DateTime.fromMillisecondsSinceEpoch(c.updated));
    return ListTile(onTap: onOpen,
      leading: c.group ? const SizedBox(width: 40, child: Center(child: AgoraGlyph('group'))) : MemberAvatar(userId: c.members.first, name: title),
      title: Text(title, maxLines: 2, overflow: TextOverflow.ellipsis, style: unread > 0 ? const TextStyle(fontWeight: FontWeight.w700) : null),
      subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        alert ? Text('Keys or people changed: look first', style: TextStyle(color: warnColor(context)))
          : Text(p != null ? '$who${p.text}' : c.left ? 'You left' : 'No messages', maxLines: 1, overflow: TextOverflow.ellipsis),
        Text(when, style: Theme.of(context).textTheme.bodySmall),
      ]),
      trailing: unread > 0 ? Badge(label: Text('$unread', semanticsLabel: '$unread new')) : null);
  }
}

class _Invite extends StatefulWidget {
  const _Invite({super.key, required this.device, required this.group, required this.onDone});

  final SecureDevice device;
  final SecureGroup group;

  /// With the conversation when joined, null when declined.
  final void Function(String? thread) onDone;

  @override
  State<_Invite> createState() => _InviteState();
}

class _InviteState extends State<_Invite> with SecureWork {
  @override
  Widget build(BuildContext context) {
    final g = widget.group, d = widget.device;
    final others = [for (final m in g.members) if (m.userId != d.userId) m.name];
    return NoticeBox(glyph: 'group', title: g.invitedBy == null ? 'Group invitation' : '${g.invitedBy} invites you to a group', children: [
      Text('With ${listNames(others)}. They will all read what you write there.'),
      if (problem != null) ProblemText(problem!.message),
      Buttons([
        FilledButton(onPressed: busy ? null : () => work(() async {
          final c = await d.joinGroup(g);
          widget.onDone(c.thread);
        }), child: const Text('Join')),
        TextButton(onPressed: busy ? null : () => work(() async {
          await d.declineGroup(g.conv);
          widget.onDone(null);
        }), child: const Text('Decline')),
      ]),
    ]);
  }
}
