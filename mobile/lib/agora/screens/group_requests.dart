import 'package:material_ui/material_ui.dart';

import '../api/group_admin.dart';
import '../services.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'profile.dart';
import 'requests.dart' show openJitsi;

/// The server's short reasons about a group interview, said plainly.
String interviewProblem(Object e) {
  final m = '$e';
  if (m.contains('already a member')) return 'This person is already in the group.';
  if (m.contains('cannot interview this user')) return "An interview with this person can't be opened.";
  if (m.contains('has not accepted the interview invitation')) {
    return "They haven't accepted the interview invitation yet, so they can't be admitted.";
  }
  if (m.contains('already decided')) return 'This interview was already decided.';
  if (m.contains('already open')) return 'An interview with this person is already open.';
  return friendlyError(e);
}

/// Manage group > Join requests: who asked to join, and the interviews in progress with them. An admin approves,
/// declines, or opens an interview (a private chat with a call link) first; members' ratings show as counts only.
class JoinRequestsScreen extends StatefulWidget {
  const JoinRequestsScreen({super.key, required this.groupId});

  final String groupId;

  @override
  State<JoinRequestsScreen> createState() => _JoinRequestsScreenState();
}

typedef _Data = ({List<JoinRequest> requests, List<GroupInterview>? interviews});

class _JoinRequestsScreenState extends State<JoinRequestsScreen> {
  String? _busy;

  Future<_Data> _load() async {
    final api = AgoraScope.of(context).agora.groupAdmin;
    final requests = await api.joinRequests(widget.groupId);
    List<GroupInterview>? interviews;
    try {
      interviews = await api.openInterviews(widget.groupId);
    } catch (_) {
      interviews = null; // said in their own section; the requests still work
    }
    return (requests: requests, interviews: interviews);
  }

  Future<void> _run(String id, Future<void> Function() call, String done, Future<void> Function() reload,
      {String Function(Object e) problem = friendlyError}) async {
    setState(() => _busy = id);
    try {
      await call();
      if (mounted) showAgoraSnack(context, done);
    } catch (e) {
      if (mounted) showAgoraSnack(context, problem(e));
    }
    await reload();
    if (mounted) setState(() => _busy = null);
  }

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora.groupAdmin;
    return Scaffold(
      appBar: AppBar(title: const Text('Join requests')),
      body: AgoraLoader<_Data>(load: _load, builder: (context, d, reload) {
        final interviews = d.interviews;
        final interviewing = {for (final i in interviews ?? const <GroupInterview>[]) i.newcomerId};
        final names = {for (final r in d.requests) r.userId: r.displayName};
        return ListView(padding: const EdgeInsets.only(bottom: 32), children: [
          if (interviews == null) PartProblem(text: 'Could not load interviews.', error: '', onRetry: reload)
          else if (interviews.isNotEmpty) ...[
            const SectionTitle('Interviews in progress'),
            for (final iv in interviews) InterviewRow(key: Key('interview-${iv.id}'), interview: iv,
              name: names[iv.newcomerId], onDone: reload),
          ],
          const SectionTitle('Asking to join'),
          if (d.requests.isEmpty) const HelpText('Nobody is waiting. When someone asks to join, they appear here.'),
          for (final r in d.requests) ActionRow(below: true,
            title: Text(r.displayName),
            subtitle: Text([
              if (r.wasRemoved) 'An admin removed this person before.',
              if (r.note.isNotEmpty) r.note,
              'Asked ${agoWords(r.createdAt)}',
            ].join('\n')),
            onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(
              builder: (_) => ProfileScreen(userId: r.userId))),
            actions: [
              FilledButton(key: Key('approve-${r.id}'), onPressed: _busy != null ? null : () => _run(r.id,
                  () => api.approve(widget.groupId, r.id), '${r.displayName} is in the group.', reload),
                child: Text('Approve', semanticsLabel: 'Approve ${r.displayName}')),
              OutlinedButton(key: Key('decline-${r.id}'), onPressed: _busy != null ? null : () => _run(r.id,
                  () => api.decline(widget.groupId, r.id), 'Declined.', reload),
                child: Text('Decline', semanticsLabel: 'Decline ${r.displayName}')),
              if (interviews != null && !interviewing.contains(r.userId)) TextButton(key: Key('interview-start-${r.id}'),
                onPressed: _busy != null ? null : () => _run(r.id,
                  () => api.startInterview(widget.groupId, r.userId),
                  'Interview opened. ${r.displayName} was invited to a private chat with the group.', reload,
                  problem: interviewProblem),
                child: Text('Interview first', semanticsLabel: 'Interview ${r.displayName} first')),
              if (r.note.isNotEmpty) ReportContent('groups:join_note', r.id, 'this note'),
            ]),
        ]);
      }));
  }
}

/// One undecided interview: the members' ratings so far, its chat and call, and the admin's decision.
class InterviewRow extends StatefulWidget {
  const InterviewRow({super.key, required this.interview, this.name, required this.onDone});

  final GroupInterview interview;

  /// From the join request; looked up when the request is already gone.
  final String? name;
  final Future<void> Function() onDone;

  @override
  State<InterviewRow> createState() => _InterviewRowState();
}

class _InterviewRowState extends State<InterviewRow> {
  (int, int)? _ratings;
  bool _ratingsFailed = false;
  String? _name;
  bool _started = false;

  String get _who => widget.name ?? _name ?? 'The newcomer';

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_started) return;
    _started = true;
    final api = AgoraScope.of(context).agora;
    api.groupAdmin.interviewRatings(widget.interview.id).then((r) {
      if (mounted) setState(() => _ratings = r);
    }, onError: (Object _) {
      if (mounted) setState(() => _ratingsFailed = true);
    });
    if (widget.name == null) {
      api.profileOf(widget.interview.newcomerId).then((p) {
        if (mounted && p.displayName.isNotEmpty) setState(() => _name = p.displayName);
      }, onError: (Object _) {});
    }
  }

  Future<void> _decide(bool admit) async {
    final done = await confirmAndRun(context,
      title: admit ? 'Admit $_who?' : "Don't admit $_who?",
      body: admit ? 'They join the group and its chat.' : 'They are told the group decided not to admit them.',
      action: admit ? 'Admit' : "Don't admit", danger: !admit, problem: interviewProblem,
      run: () => AgoraScope.of(context).agora.groupAdmin.decideInterview(widget.interview.id, admit: admit));
    if (!done) return;
    if (mounted) {
      showAgoraSnack(context, admit ? '$_who was admitted to the group.'
        : '$_who was told the group decided not to admit them.');
    }
    await widget.onDone();
  }

  @override
  Widget build(BuildContext context) {
    final iv = widget.interview;
    final r = _ratings;
    return ActionRow(below: true, leading: const AgoraGlyph('talk'),
      title: Text(_who),
      subtitle: Text(_ratingsFailed ? 'Fit ratings could not be loaded.'
        : r == null ? 'Loading fit ratings…'
        : r.$1 + r.$2 == 0 ? 'No fit ratings from members yet.'
        : "Members' ratings so far: ${r.$1} good fit, ${r.$2} not a fit."),
      actions: [
        FilledButton(key: Key('admit-${iv.id}'), onPressed: () => _decide(true),
          child: Text('Admit', semanticsLabel: 'Admit $_who')),
        OutlinedButton(key: Key('refuse-${iv.id}'), onPressed: () => _decide(false),
          child: Text("Don't admit", semanticsLabel: 'Do not admit $_who')),
        if (iv.conversationId != null) TextButton(key: Key('interview-chat-${iv.id}'),
          onPressed: () => AgoraScope.of(context).push.openChat(iv.conversationId),
          child: const Text('Open the interview chat')),
        if (iv.callUrl != null) TextButton(onPressed: () => openJitsi(context, iv.callUrl!),
          child: const Text('Join the video call')),
      ]);
  }
}
