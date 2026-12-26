import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/agora_models.dart';
import '../api/mvp_models.dart';
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'connections.dart';
import 'profile.dart';
import '../widgets/errors.dart';
import 'connect_dialog.dart';

/// Requests: incoming (accept / decline), outgoing (withdraw), and
/// interviews opened by accepting (open the Zulip DM, join the Jitsi call,
/// rate the fit afterwards).
///
/// The server keeps no "list my interviews" route (requests/router.py), so
/// interviews returned by accept are remembered on this device.
class RequestsScreen extends StatelessWidget {
  const RequestsScreen({super.key, this.initialTab = 0});

  /// 0 incoming, 1 sent, 2 interviews, 3 connections.
  final int initialTab;

  @override
  Widget build(BuildContext context) => DefaultTabController(
    length: 4, initialIndex: initialTab,
    child: const Column(children: [
      TabBar(isScrollable: true, tabAlignment: TabAlignment.start, tabs: [
        Tab(text: 'Incoming'), Tab(text: 'Sent'), Tab(text: 'Interviews'), Tab(text: 'Connections')]),
      Expanded(child: TabBarView(children: [
        _RequestList(incoming: true),
        _RequestList(incoming: false),
        InterviewList(),
        ConnectionList(),
      ])),
    ]));
}

/// [RequestsScreen] as its own page (from an alert or a profile).
class RequestsPage extends StatelessWidget {
  const RequestsPage({super.key, this.initialTab = 0});

  final int initialTab;

  @override
  Widget build(BuildContext context) => Scaffold(appBar: AppBar(title: const Text('Requests')),
    body: RequestsScreen(initialTab: initialTab));
}

/// Interviews remembered on this device (key `agora.interviews` in the store).
class InterviewMemory {
  static const key = 'agora.interviews';

  static Future<List<(Interview, String)>> load(AgoraServices s) async {
    final raw = await s.store.read(key);
    if (raw == null) return [];
    return [
      for (final e in (jsonDecode(raw) as List).cast<Map<String, Object?>>())
        (Interview.fromJson(e), (e['other_user_id'] as String?) ?? ''),
    ];
  }

  static Future<void> add(AgoraServices s, Interview iv, String otherUserId) async {
    final raw = await s.store.read(key);
    final list = raw == null ? <Object?>[] : jsonDecode(raw) as List;
    list.add({'id': iv.id, 'kind': iv.kind, 'conversation_id': iv.conversationId,
      'jitsi_url': iv.jitsiUrl, 'rate_due_at': iv.rateDueAt?.toIso8601String(),
      'status': iv.status, 'other_user_id': otherUserId});
    await s.store.write(key, jsonEncode(list));
  }

  static Future<void> remove(AgoraServices s, String id) async {
    final raw = await s.store.read(key);
    if (raw == null) return;
    final list = (jsonDecode(raw) as List).where((e) => (e as Map)['id'] != id).toList();
    await s.store.write(key, jsonEncode(list));
  }
}

Future<void> openJitsi(BuildContext context, String url) async {
  final ok = await launchUrl(Uri.parse(url), mode: LaunchMode.externalApplication);
  if (!ok && context.mounted) showAgoraSnack(context, 'Could not open the call. Try again.');
}

class _RequestList extends StatelessWidget {
  const _RequestList({required this.incoming});

  final bool incoming;

  @override
  Widget build(BuildContext context) {
    final services = AgoraScope.of(context);
    final api = services.agora;
    return AgoraLoader<List<ConnectRequest>>(
      load: () => incoming ? api.incomingRequests() : api.outgoingRequests(),
      builder: (context, items, reload) {
        final pending = items.where((r) => r.status == 'pending').toList();
        if (pending.isEmpty) {
          return emptyList(incoming ? 'No requests waiting for you.' : 'No pending requests sent.');
        }
        Future<void> run(Future<void> Function() call, String done) async {
          try {
            await call();
            if (context.mounted) showAgoraSnack(context, done);
          } catch (e) {
            if (context.mounted) showAgoraError(context, e);
          }
          await reload();
        }
        Future<void> accept(ConnectRequest r) async {
          try {
            final res = await api.acceptRequest(r.id);
            await InterviewMemory.add(services, res.interview, r.fromUserId);
            if (context.mounted) {
              await showModalBottomSheet<void>(context: context,
                builder: (_) => InterviewSheet(interview: res.interview, otherUserId: r.fromUserId));
            }
          } catch (e) {
            if (context.mounted) showAgoraError(context, e);
          }
          await reload();
        }
        return ListView.separated(
          itemCount: pending.length,
          separatorBuilder: (_, _) => const Divider(height: 1),
          itemBuilder: (context, i) {
            final r = pending[i];
            final other = incoming ? r.fromUserId : r.toUserId;
            return ListTile(
              title: UserName(userId: other),
              subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(r.note.isEmpty ? 'No note' : r.note),
                if (r.proposedTime case final t?) Text('Suggested time: ${suggestedTimeWords(context, t)}'),
                if (incoming && r.note.isNotEmpty) ReportContent('requests:request', r.id, 'this note'),
              ]),
              onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(
                builder: (_) => ProfileScreen(userId: other))),
              trailing: incoming
                ? Row(mainAxisSize: MainAxisSize.min, children: [
                    IconButton(tooltip: 'Decline', icon: const Icon(Icons.close),
                      onPressed: () async {
                        final d = await showDialog<(String, bool)>(context: context,
                          builder: (_) => const DeclineDialog());
                        if (d == null) return;
                        await run(() => api.declineRequest(r.id, note: d.$1, shareNote: d.$2), 'Declined');
                      }),
                    IconButton(tooltip: 'Accept', icon: const Icon(Icons.check),
                      onPressed: () => accept(r)),
                  ])
                : TextButton(onPressed: () => run(() => api.withdrawRequest(r.id), 'Withdrawn'),
                    child: const Text('Withdraw')));
          });
      });
  }
}

/// After accepting: the chat is in Chats, the call is a Jitsi link.
class InterviewSheet extends StatelessWidget {
  const InterviewSheet({super.key, required this.interview, required this.otherUserId});

  final Interview interview;
  final String otherUserId;

  @override
  Widget build(BuildContext context) {
    final services = AgoraScope.of(context);
    final jitsi = interview.jitsiUrl;
    return SafeArea(child: Padding(padding: const EdgeInsets.all(16), child: Column(
      mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('Request accepted', style: Theme.of(context).textTheme.titleLarge),
        const SizedBox(height: 8),
        const Text('A private chat is open for you both. Meet for a short call, '
          'then say whether it was a good fit (they never see your answer).'),
        const SizedBox(height: 16),
        FilledButton.icon(icon: const Icon(Icons.chat_bubble_outline),
          label: const Text('Open the chat'),
          onPressed: () {
            Navigator.of(context).popUntil((r) => r.isFirst);
            services.push.openChat(interview.conversationId);
          }),
        if (jitsi != null) OutlinedButton.icon(icon: const Icon(Icons.videocam_outlined),
          label: const Text('Join the video call'), onPressed: () => openJitsi(context, jitsi)),
      ])));
  }
}

class InterviewList extends StatefulWidget {
  const InterviewList({super.key});

  @override
  State<InterviewList> createState() => _InterviewListState();
}

class _InterviewListState extends State<InterviewList> {
  @override
  Widget build(BuildContext context) {
    final services = AgoraScope.of(context);
    return AgoraLoader<List<(Interview, String)>>(
      load: () async {
        // The server's list works on every device. Interviews remembered on this phone are the
        // fallback when it cannot be read.
        try {
          return [for (final iv in await services.agora.interviews())
            if (!iv.myRatingDone) (iv, iv.otherUserId ?? '')];
        } on Exception {
          return InterviewMemory.load(services);
        }
      },
      builder: (context, items, reload) {
        if (items.isEmpty) return emptyList('Interviews you accept appear here.');
        return ListView(children: [for (final (iv, other) in items) ActionRow(below: true,
          title: iv.otherDisplayName != null ? Text(iv.otherDisplayName!)
            : other.isEmpty ? const Text('Group interview') : UserName(userId: other),
          subtitle: Text(iv.rateDueAt == null ? 'Interview'
            : 'Rate the fit by ${suggestedTimeWords(context, iv.rateDueAt!)}'),
          actions: [
            if (iv.conversationId != null) OutlinedButton(key: Key('interview-open-${iv.id}'),
              onPressed: () => services.push.openChat(iv.conversationId), child: const Text('Open the chat')),
            if (iv.jitsiUrl != null) IconButton(tooltip: 'Join call',
              icon: const Icon(Icons.videocam_outlined),
              onPressed: () => openJitsi(context, iv.jitsiUrl!)),
            TextButton(child: const Text('Rate fit'), onPressed: () async {
              final rated = await showDialog<bool>(context: context,
                builder: (_) => FitRatingDialog(interviewId: iv.id));
              if (rated == true) {
                await InterviewMemory.remove(services, iv.id);
                await reload();
              }
            }),
          ])]);
      });
  }
}

/// Decline with an optional note. The note stays private unless the member
/// chooses to share it (`POST /requests/{id}/decline` note, share_note).
class DeclineDialog extends StatefulWidget {
  const DeclineDialog({super.key});

  @override
  State<DeclineDialog> createState() => _DeclineDialogState();
}

class _DeclineDialogState extends State<DeclineDialog> {
  final _note = TextEditingController();
  bool _share = false;

  @override
  void dispose() {
    _note.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Decline this request?'),
    content: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, children: [
      TextField(key: const Key('decline-note'), controller: _note, maxLength: 300, maxLines: 3,
        decoration: const InputDecoration(labelText: 'Note (optional)')),
      CheckboxListTile(key: const Key('decline-share'), contentPadding: EdgeInsets.zero, value: _share,
        onChanged: (v) => setState(() => _share = v ?? false),
        title: const Text('Show them this note'),
        subtitle: const Text('Off: the note is only for you.')),
    ])),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
      FilledButton(key: const Key('decline-confirm'),
        onPressed: () => Navigator.pop(context, (_note.text.trim(), _share && _note.text.trim().isNotEmpty)),
        child: const Text('Decline')),
    ]);
}

/// Private good-fit rating (`POST /requests/interviews/{id}/rate`).
class FitRatingDialog extends StatefulWidget {
  const FitRatingDialog({super.key, required this.interviewId});

  final String interviewId;

  @override
  State<FitRatingDialog> createState() => _FitRatingDialogState();
}

class _FitRatingDialogState extends State<FitRatingDialog> {
  bool? _fit;
  final _note = TextEditingController();

  @override
  void dispose() {
    _note.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Was it a good fit?'),
    content: Column(mainAxisSize: MainAxisSize.min, children: [
      const Text('Only you see this answer.'),
      SegmentedButton<bool>(
        emptySelectionAllowed: true,
        segments: const [
          ButtonSegment(value: true, label: Text('Good fit')),
          ButtonSegment(value: false, label: Text('Not a fit')),
        ],
        selected: {?_fit},
        onSelectionChanged: (s) => setState(() => _fit = s.isEmpty ? null : s.first)),
      TextField(controller: _note, maxLength: 1000, maxLines: 2,
        decoration: const InputDecoration(hintText: 'Private note (optional)')),
    ]),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Later')),
      FilledButton(onPressed: _fit == null ? null : () async {
        try {
          await AgoraScope.of(context).agora.rateInterview(widget.interviewId,
            goodFit: _fit!, note: _note.text.trim());
          if (context.mounted) Navigator.pop(context, true);
        } catch (e) {
          if (context.mounted) showAgoraError(context, e);
        }
      }, child: const Text('Save')),
    ]);
}

/// Request rows carry user ids only; resolve the display name through
/// `GET /v1/profile/{id}` (cached per session). Falls back to [unknown]: an id means nothing to people.
/// TODO(reconcile): ask the requests module to embed display names instead.
class UserName extends StatelessWidget {
  const UserName({super.key, required this.userId});

  final String userId;

  static const unknown = 'A member';
  static final Map<String, Future<String>> _cache = {};

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    final future = _cache.putIfAbsent(userId, () => api.profileOf(userId)
      .then((p) => p.displayName.isEmpty ? unknown : p.displayName)
      .catchError((Object _) {
        _cache.remove(userId);
        return unknown;
      }));
    return FutureBuilder<String>(future: future,
      builder: (context, snap) => Text(snap.data ?? unknown));
  }
}
