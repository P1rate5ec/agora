/// One conversation (web: Conversation.tsx).
library;

import 'dart:async';

import 'package:flutter/services.dart' show Clipboard, ClipboardData;
import 'package:material_ui/material_ui.dart';

import '../../widgets/agora_glyph.dart';
import '../api.dart' show SecureConfig;
import '../base.dart' show listNames;
import '../client.dart';
import '../errors.dart';
import '../models.dart';
import '../trust.dart' show ContactStatus;
import 'composer.dart';
import 'details.dart';
import 'parts.dart';
import 'review.dart';

const _page = 40;

class ConversationScreen extends StatefulWidget {
  const ConversationScreen({super.key, required this.device, required this.thread, required this.config});

  final SecureDevice device;
  final String thread;
  final SecureConfig config;

  @override
  State<ConversationScreen> createState() => _ConversationScreenState();
}

class _ConversationScreenState extends State<ConversationScreen> {
  List<StoredMessage>? _items;
  bool _more = false;
  int _limit = _page, _turn = 0;
  String? _loadProblem, _checkProblem;
  String _checked = '';

  SecureDevice get _d => widget.device;

  @override
  void initState() {
    super.initState();
    _d.addListener(_changed);
    _changed();
  }

  @override
  void dispose() {
    _d.removeListener(_changed);
    super.dispose();
  }

  void _changed() {
    if (_d.isGone) return;
    unawaited(_load());
    final c = _d.conversation(widget.thread);
    if (c == null) return;
    // Only what is on the screen counts as read.
    if (WidgetsBinding.instance.lifecycleState case null || AppLifecycleState.resumed) {
      unawaited(_d.markRead(widget.thread).catchError((Object _) {}));
    }
    // Everyone's keys are looked at when the conversation opens or its people change, so a change shows before writing.
    final users = [for (final u in c.members) if (u != _d.userId) u];
    if (users.isNotEmpty && users.join(',') != _checked) {
      _checked = users.join(',');
      unawaited(_check(users));
    }
  }

  Future<void> _check(List<String> users) async {
    String? problem;
    try {
      await _d.check(users, thread: widget.thread);
    } on Object {
      problem = 'Could not look up keys just now. They are checked again before anything is sent.';
    }
    if (mounted) setState(() => _checkProblem = problem);
  }

  Future<void> _load() async {
    final turn = ++_turn;
    try {
      final r = await _d.messages(widget.thread, limit: _limit);
      if (mounted && turn == _turn) setState(() { _items = r.items; _more = r.more; _loadProblem = null; });
    } on Object catch (e) {
      if (mounted && turn == _turn && !_d.isGone) setState(() => _loadProblem = secureProblem(e));
    }
  }

  /// What a decision led to. In the page, not in a bar over the text field.
  String? _said;
  void _note(String t) {
    if (mounted) setState(() => _said = t);
  }

  Future<void> _details() async {
    final gone = await openPage<bool>(context, DetailsScreen(device: _d, thread: widget.thread, retentionDays: widget.config.retentionDays,
      maxGroup: widget.config.maxGroup));
    if (gone == true && mounted) Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) => SecurePage(device: _d,
    title: (_) => Text(_d.conversation(widget.thread) == null ? 'Conversation' : _d.title(_d.conversation(widget.thread)!)),
    actions: [IconButton(key: const Key('secure-details'), tooltip: 'Conversation details', onPressed: _details, icon: const Icon(Icons.more_vert))],
    body: (context) {
      final c = _d.conversation(widget.thread);
      if (c == null) {
        return const Center(child: Padding(padding: EdgeInsets.all(24), child: Text('This conversation is no longer on this phone.', textAlign: TextAlign.center)));
      }
      final people = [for (final u in c.members) if (u != _d.userId) _d.contact(u)];
      final changed = [for (final p in people) if (p.status == ContactStatus.changed) p];
      final joining = c.joining.isNotEmpty && !c.left, blocked = changed.isNotEmpty || joining || c.left;
      return LayoutBuilder(builder: (context, room) => Column(children: [
        Expanded(child: CustomScrollView(reverse: true, slivers: [
          // Reversed: the newest message, and any decision to make, sit right above the text field.
          SliverToBoxAdapter(child: Column(children: [
            if (c.left) const NoticeBox(title: 'You are not in this group any more', glyph: 'withdraw', children: [Text('The messages you have stay on this phone.')]),
            if (_said != null) NoticeBox(title: _said!, glyph: 'record', children: [
              TextButton(onPressed: () => setState(() => _said = null), child: const Text('OK'))]),
            if (_loadProblem != null) Padding(padding: const EdgeInsets.all(16), child: ProblemText(_loadProblem!)),
            if (_checkProblem != null && !blocked) HelpText(_checkProblem!),
            for (final p in changed) KeyReview(key: ValueKey('${p.userId} ${p.safetyNumber}'), device: _d, contact: p, onNote: _note),
            if (joining) JoiningReview(key: ValueKey(c.joining.join()), device: _d, thread: c.thread, users: c.joining),
          ])),
          _messages(c),
          SliverToBoxAdapter(child: _Trust(people: people, group: c.group, size: c.members.length + 1)),
        ])),
        // With large text and the keyboard open there may be less room than it needs: then it scrolls.
        if (!c.left) ConstrainedBox(constraints: BoxConstraints(maxHeight: room.maxHeight * 0.75), child: SingleChildScrollView(
          child: Composer(device: _d, thread: c.thread, blocked: blocked, retentionDays: widget.config.retentionDays))),
      ]));
    });

  Widget _messages(Conversation c) {
    final items = _items;
    if (items == null) return SliverToBoxAdapter(child: _loadProblem != null ? null : const Padding(padding: EdgeInsets.all(32), child: Center(child: CircularProgressIndicator())));
    if (items.isEmpty) {
      return SliverToBoxAdapter(child: Padding(padding: const EdgeInsets.all(32), child: Text(c.left ? 'No messages.'
        : c.members.first == _d.userId && !c.group ? 'No messages yet. Only your own devices can read what you write here.'
        : 'No messages yet. Only you and ${c.group ? 'the people in this group' : _d.title(c)} can read what you write here.', textAlign: TextAlign.center)));
    }
    return SliverList.builder(itemCount: items.length + (_more ? 1 : 0), itemBuilder: (context, i) {
      if (i == items.length) {
        return TextButton(onPressed: () {
          _limit += _page;
          _load();
        }, child: const Text('Show earlier messages'));
      }
      final at = items.length - 1 - i, m = items[at], day = dayOf(m.received);
      return Column(key: ValueKey(m.key), crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (at == 0 || dayOf(items[at - 1].received) != day) Padding(padding: const EdgeInsets.only(top: 12, bottom: 4),
          child: Text(day, textAlign: TextAlign.center, style: Theme.of(context).textTheme.bodySmall)),
        MessageTile(device: _d, message: m, group: c.group),
      ]);
    });
  }
}

/// Whether the keys were compared, at the top of the conversation.
class _Trust extends StatelessWidget {
  const _Trust({required this.people, required this.group, required this.size});

  final List<ContactView> people;
  final bool group;
  final int size;

  @override
  Widget build(BuildContext context) {
    final verified = people.isNotEmpty && people.every((p) => p.status == ContactStatus.verified);
    return Padding(padding: const EdgeInsets.fromLTRB(16, 12, 16, 4), child: Wrap(alignment: WrapAlignment.center, spacing: 8, runSpacing: 4, children: [
      if (group) Text('$size people'),
      if (verified && group) Text('All verified', style: TextStyle(color: okColor(context))),
      if (!group && people.isNotEmpty) TrustTag(people.first),
    ]));
  }
}

class MessageTile extends StatefulWidget {
  const MessageTile({super.key, required this.device, required this.message, required this.group});

  final SecureDevice device;
  final StoredMessage message;
  final bool group;

  @override
  State<MessageTile> createState() => _MessageTileState();
}

class _MessageTileState extends State<MessageTile> with SecureWork {
  Future<void> _menu() async {
    final m = widget.message;
    final what = await showModalBottomSheet<String>(context: context, useSafeArea: true, builder: (c) => SafeArea(child: Column(
      mainAxisSize: MainAxisSize.min, children: [
        ListTile(leading: const AgoraGlyph('duplicate'), title: const Text('Copy the text'), subtitle: const Text('Other apps can read what you copy'),
          onTap: () => Navigator.pop(c, 'copy')),
        ListTile(leading: const AgoraGlyph('erase'), title: const Text('Delete from this phone'), onTap: () => Navigator.pop(c, 'delete')),
      ])));
    if (!mounted) return;
    if (what == 'copy') await Clipboard.setData(ClipboardData(text: m.body));
    if (what != 'delete' || !mounted) return;
    await askThen(context, title: 'Delete this message?', body: 'It is deleted from this phone only. Others keep their copies.', action: 'Delete',
      danger: true, run: () => widget.device.forget(m));
  }

  @override
  Widget build(BuildContext context) {
    final m = widget.message, d = widget.device, colors = Theme.of(context).colorScheme, small = Theme.of(context).textTheme.bodySmall;
    final skip = problem?.code == 'no_devices' && problem!.users.isNotEmpty && widget.group;
    final meta = [
      clockText(context, m.received),
      if (m.expiresAt != null) expiryText(m.expiresAt!),
      if (!m.outgoing && m.received - m.sent > 3600000) 'Written ${dayOf(m.sent)} ${clockText(context, m.sent)}',
      if (m.status == 'sending' && !busy) 'Not confirmed',
      if (m.outgoing && m.status == 'sent') 'Sent',
    ];
    return Align(alignment: m.outgoing ? AlignmentDirectional.centerEnd : AlignmentDirectional.centerStart, child: FractionallySizedBox(widthFactor: 0.88,
      child: Align(alignment: m.outgoing ? AlignmentDirectional.centerEnd : AlignmentDirectional.centerStart, child: Card(
        margin: const EdgeInsets.symmetric(horizontal: 12, vertical: 4), color: m.outgoing ? colors.secondaryContainer : colors.surfaceContainerHigh,
        child: InkWell(onLongPress: _menu, borderRadius: BorderRadius.circular(12), child: Padding(padding: const EdgeInsets.all(12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, spacing: 4, children: [
            if (widget.group || m.outgoing) Text(m.outgoing ? 'You' : d.name(m.fromUser), style: small?.copyWith(fontWeight: FontWeight.w700)),
            Text(m.body),
            Text(meta.join(' · '), style: small),
            if (m.outgoing && m.missed.isNotEmpty) Text('Not delivered to ${listNames([for (final u in m.missed) d.name(u)])}',
              style: small?.copyWith(color: warnColor(context))),
            if (m.status == 'failed' || m.status == 'sending') ...[
              if (problem != null || m.error != null) ProblemText('Not sent. ${problem?.message ?? m.error}'),
              Buttons([
                OutlinedButton(onPressed: busy ? null : () => work(() => d.retry(m, skipMissing: skip)),
                  child: Text(busy ? 'Sending…' : skip ? 'Send to the others' : 'Try again')),
                TextButton(onPressed: busy ? null : () => work(() => d.forget(m)), child: const Text('Delete')),
              ]),
            ],
          ])))))));
  }
}
