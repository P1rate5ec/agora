import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../api/group_admin.dart' show PersonRow;
import '../services.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/safety_menu.dart';
import 'connect_dialog.dart';
import 'requests.dart' show RequestsPage;

/// What the member can do on someone else's profile: Message or Connect, Follow, and the quiet tools (mute,
/// restrict, block, report). Each state is asked of the server on its own, so one failing never hides the rest,
/// and Block and Report always work.
class PersonActions extends StatefulWidget {
  const PersonActions({super.key, required this.profile});

  final AgoraProfile profile;

  @override
  State<PersonActions> createState() => _PersonActionsState();
}

/// Where the two members stand with each other.
enum _Tie { unknown, none, sent, received, connected }

class _PersonActionsState extends State<PersonActions> {
  _Tie _tie = _Tie.unknown;
  String? _conversationId;
  Object? _tieError;

  /// Null: not known (not shown), as on the web.
  bool? _following, _muted, _restricted;
  bool _busy = false;
  bool _started = false;

  String get _id => widget.profile.userId;
  String get _name => widget.profile.displayName.isEmpty ? 'this member' : widget.profile.displayName;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_started) return;
    _started = true;
    final api = AgoraScope.of(context).agora;
    _loadTie();
    void quietly(Future<bool> state, void Function(bool v) set) => state.then((v) {
      if (mounted) setState(() => set(v));
    }, onError: (Object _) {});
    quietly(api.followState(_id), (v) => _following = v);
    quietly(api.controls.muted().then((l) => l.any((p) => p.userId == _id)), (v) => _muted = v);
    quietly(api.controls.restricted().then((l) => l.any((p) => p.userId == _id)), (v) => _restricted = v);
  }

  Future<void> _loadTie() async {
    if (_tieError != null) setState(() => _tieError = null);
    final api = AgoraScope.of(context).agora;
    try {
      final (connections, sent, received) = await (api.groupAdmin.connections(), api.outgoingRequests(),
        api.incomingRequests()).wait;
      if (!mounted) return;
      PersonRow? c;
      for (final p in connections) {
        if (p.userId == _id) c = p;
      }
      setState(() {
        _conversationId = c?.conversationId;
        _tie = c != null ? _Tie.connected
          : sent.any((r) => r.toUserId == _id && r.status == 'pending') ? _Tie.sent
          : received.any((r) => r.fromUserId == _id && r.status == 'pending') ? _Tie.received : _Tie.none;
      });
    } on ParallelWaitError<Object?, (AsyncError?, AsyncError?, AsyncError?)> catch (e) {
      final (a, b, c) = e.errors;
      if (mounted) setState(() => _tieError = (a ?? b ?? c)!.error);
    }
  }

  Future<void> _connect() async {
    final draft = await showDialog<ConnectDraft>(context: context,
      builder: (_) => ConnectNoteDialog(name: _name));
    if (draft == null || !mounted) return;
    setState(() => _busy = true);
    try {
      await AgoraScope.of(context).agora.sendRequest(_id, note: draft.note,
        proposedTime: draft.time);
      if (mounted) {
        setState(() => _tie = _Tie.sent);
        showAgoraSnack(context, 'Request sent to $_name.');
      }
    } catch (e) {
      if (mounted) showSendRequestError(context, e);
    }
    if (mounted) setState(() => _busy = false);
  }

  Future<void> _toggle(bool now, Future<void> Function() call, void Function(bool v) set, String done,
      String doing) async {
    setState(() { _busy = true; set(!now); });
    try {
      await call();
      if (mounted) showAgoraSnack(context, done);
    } catch (e) {
      if (mounted) {
        setState(() => set(now));
        showAgoraError(context, e, doing: doing);
      }
    }
    if (mounted) setState(() => _busy = false);
  }

  Future<void> _removeConnection() async {
    final done = await confirmAndRun(context, title: 'Remove $_name from your connections?',
      body: 'They are not told. Your profile fields for connections are hidden from them again, and you would need '
        'a new request to connect.', action: 'Remove', danger: true,
      run: () => AgoraScope.of(context).agora.removeConnection(_id));
    if (!done || !mounted) return;
    setState(() { _tie = _Tie.none; _conversationId = null; });
    showAgoraSnack(context, '$_name is no longer a connection.');
  }

  Widget? _main() => switch (_tie) {
    _Tie.unknown => _tieError == null ? null
      : PartProblem(text: 'Could not check if you are connected.', error: _tieError!, onRetry: _loadTie),
    _Tie.connected => FilledButton.icon(key: const Key('profile-message'), icon: const AgoraGlyph('talk'),
      label: const Text('Message'), onPressed: _conversationId == null ? null
        : () => AgoraScope.of(context).push.openChat(_conversationId)),
    _Tie.received => FilledButton(key: const Key('profile-answer'), child: const Text('Answer their request'),
      onPressed: () async {
        await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const RequestsPage()));
        await _loadTie();
      }),
    final t => FilledButton.icon(key: const Key('profile-connect'), icon: const AgoraGlyph('bond'),
      label: Text(t == _Tie.sent ? 'Request sent' : 'Connect'),
      onPressed: t == _Tie.sent || _busy ? null : _connect),
  };

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    final following = _following, muted = _muted, restricted = _restricted;
    Widget tool(String key, IconData icon, String label, VoidCallback onTap) => OutlinedButton.icon(key: Key(key),
      icon: Icon(icon), label: Text(label), onPressed: _busy ? null : onTap);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (_tie == _Tie.connected) Padding(padding: const EdgeInsets.only(bottom: 8),
        child: Text('Connected', style: Theme.of(context).textTheme.labelLarge)),
      ?_main(),
      if (_tie == _Tie.connected && _conversationId == null) const HelpText('Your private chat is being set up.',
        padding: EdgeInsets.only(top: 4)),
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 4, children: [
        if (following != null) tool('profile-follow', following ? Icons.check_rounded : Icons.add_rounded,
          following ? 'Following' : 'Follow', () => _toggle(following,
            () => following ? api.unfollowOnFeed(_id) : api.followOnFeed(_id), (v) => _following = v,
            following ? 'You unfollowed $_name.' : 'You follow $_name.', 'change that')),
        if (muted != null) tool('profile-mute', Icons.volume_off_outlined, muted ? 'Unmute' : 'Mute',
          () => _toggle(muted, () => muted ? api.controls.unmute(_id) : api.controls.mute(_id), (v) => _muted = v,
            muted ? '$_name is unmuted.'
              : "$_name is muted. Their posts and messages are hidden from you; they aren't told.", 'change mute')),
        if (restricted != null) tool('profile-restrict', Icons.do_not_disturb_on_outlined,
          restricted ? 'Unrestrict' : 'Restrict', () => _toggle(restricted,
            () => restricted ? api.controls.unrestrict(_id) : api.controls.restrict(_id), (v) => _restricted = v,
            restricted ? '$_name is no longer restricted.'
              : "$_name is restricted. Their connect requests go quietly to your filtered requests; they aren't told.",
            'change restrict')),
        if (_tie == _Tie.connected) tool('profile-disconnect', Icons.person_remove_outlined, 'Remove connection',
          _removeConnection),
        tool('profile-report', Icons.flag_outlined, 'Report',
          () => reportContent(context, kind: 'profile', targetId: _id, targetUserId: _id)),
        tool('profile-block', Icons.block, 'Block', () async {
          final nav = Navigator.of(context);
          final messenger = ScaffoldMessenger.maybeOf(context);
          final done = await confirmAndRun(context, title: 'Block $_name?',
            body: 'They will not be able to see you, match with you or message you.', action: 'Block', danger: true,
            run: () => api.block(_id));
          if (!done) return;
          messenger?.showSnackBar(const SnackBar(content: Text('Blocked')));
          if (nav.mounted) await nav.maybePop();
        }),
      ]),
      const HelpText('Block, mute and restrict are private: they are not told. Reports go to Agora\'s moderators.',
        padding: EdgeInsets.only(top: 8)),
    ]);
  }
}
