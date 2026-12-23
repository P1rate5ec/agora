import 'package:material_ui/material_ui.dart';

import '../api/account_controls.dart';
import '../api/agora_models.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'profile.dart';
import 'requests.dart' show InterviewSheet, UserName;

/// Safety > People: blocked, muted and restricted people, each with a way back. Nobody is told about any of it.
class SafetyPeople extends StatelessWidget {
  const SafetyPeople({super.key});

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    return ListView(padding: const EdgeInsets.only(bottom: 32), children: [
      const HelpText('These change only what you see and who can reach you. Nobody is told when you mute or '
        'restrict them. Use the menu on someone\'s profile to add them.', padding: EdgeInsets.fromLTRB(16, 16, 16, 0)),
      _PeopleList(title: 'Blocked people', empty: 'You have not blocked anyone.', action: 'Unblock', name: 'unblock',
        load: () async => [for (final b in await api.care.blocked())
          QuietPerson(userId: b.userId, displayName: b.displayName)],
        remove: api.care.unblock,
        question: (n) => 'They will be able to see you and contact you again.'),
      _PeopleList(title: 'Muted people', empty: 'You have not muted anyone.', action: 'Unmute', name: 'unmute',
        note: 'Their posts and messages are hidden from you.', load: api.controls.muted, remove: api.controls.unmute),
      _PeopleList(title: 'Restricted people', empty: 'You have not restricted anyone.', action: 'Remove',
        name: 'unrestrict', note: 'Their connect requests go quietly to your filtered requests. They can still see '
          'your public posts.', load: api.controls.restricted, remove: api.controls.unrestrict),
    ]);
  }
}

/// One list with its own loading, error and empty states, so one failure never hides the other lists.
class _PeopleList extends StatefulWidget {
  const _PeopleList({required this.title, required this.empty, required this.action, required this.name,
    required this.load, required this.remove, this.note, this.question});

  final String title;
  final String empty;
  final String action;

  /// Prefix of the row's button key: `<name>-<user id>`.
  final String name;
  final String? note;
  final Future<List<QuietPerson>> Function() load;
  final Future<void> Function(String userId) remove;

  /// Asked before undoing, when set.
  final String Function(String name)? question;

  @override
  State<_PeopleList> createState() => _PeopleListState();
}

class _PeopleListState extends State<_PeopleList> {
  List<QuietPerson>? _items;
  Object? _error;
  String? _busy;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    if (_error != null) setState(() => _error = null);
    try {
      final items = await widget.load();
      if (mounted) setState(() => _items = items);
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _remove(QuietPerson p) async {
    final q = widget.question;
    if (q != null) {
      if (!await confirmAndRun(context, title: '${widget.action} ${p.displayName}?', body: q(p.displayName),
          action: widget.action, run: () => widget.remove(p.userId))) {
        return;
      }
    } else {
      setState(() => _busy = p.userId);
      try {
        await widget.remove(p.userId);
      } catch (e) {
        if (mounted) {
          setState(() => _busy = null);
          showAgoraError(context, e, doing: 'change that');
        }
        return;
      }
    }
    if (mounted) {
      setState(() {
        _busy = null;
        _items = [for (final x in _items ?? const <QuietPerson>[]) if (x.userId != p.userId) x];
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final items = _items;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      SectionTitle(widget.title),
      if (widget.note != null) HelpText(widget.note!),
      if (_error != null) PartProblem(text: 'Could not load this list.', error: _error!, onRetry: _load)
      else if (items == null) const Padding(padding: EdgeInsets.all(16),
        child: LinearProgressIndicator(semanticsLabel: 'Loading'))
      else if (items.isEmpty) HelpText(widget.empty)
      else for (final p in items) ActionRow(title: Text(p.displayName),
        onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(
          builder: (_) => ProfileScreen(userId: p.userId))),
        actions: [TextButton(key: Key('${widget.name}-${p.userId}'),
          onPressed: _busy == null ? () => _remove(p) : null,
          child: Text(widget.action, semanticsLabel: '${widget.action} ${p.displayName}'))]),
    ]);
  }
}

const contactAllowText = {'everyone': 'Everyone', 'fields': 'People in my fields',
  'groups': 'People I share a group with', 'nobody': 'Nobody'};
const _outsideText = {'filter': 'Put them in my filtered requests', 'refuse': "Don't let them send one"};

/// Safety > Requests: who may send connect requests, what happens to the rest, and the requests that were set aside.
class ContactSettings extends StatelessWidget {
  const ContactSettings({super.key});

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora.controls;
    return AgoraLoader<ContactPrefs>(
      load: api.contactPrefs,
      builder: (context, p, reload) {
        Future<void> save({String? allow, String? outside}) async {
          try {
            await api.setContactPrefs(allow: allow ?? p.allow, outside: outside ?? p.outside);
          } catch (e) {
            if (context.mounted) showAgoraError(context, e, doing: 'save');
          }
          await reload();
        }
        return ListView(padding: const EdgeInsets.only(bottom: 32), children: [
          const SectionTitle('Who can send me connect requests'),
          RadioGroup<String>(groupValue: p.allow, onChanged: (v) { if (v != null) save(allow: v); },
            child: Column(children: [for (final e in contactAllowText.entries)
              RadioListTile<String>(key: Key('allow-${e.key}'), value: e.key, title: Text(e.value))])),
          if (p.limited) const HelpText('Some members can only send you a request when you share a group with them, '
            'whatever you choose here.'),
          const SectionTitle('Requests from anyone else'),
          RadioGroup<String>(groupValue: p.outside, onChanged: (v) { if (v != null) save(outside: v); },
            child: Column(children: [for (final e in _outsideText.entries)
              RadioListTile<String>(key: Key('outside-${e.key}'), value: e.key, title: Text(e.value))])),
          const Divider(),
          ListTile(key: const Key('filtered-requests'), title: const Text('Filtered requests'),
            subtitle: const Text('From people outside your choice above, or people you restricted'),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(
              builder: (_) => const FilteredRequestsScreen()))),
        ]);
      });
  }
}

/// Requests that skipped the inbox. No one was notified; accepting works as in the inbox.
class FilteredRequestsScreen extends StatelessWidget {
  const FilteredRequestsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    return Scaffold(
      appBar: AppBar(title: const Text('Filtered requests')),
      body: AgoraLoader<List<ConnectRequest>>(
        load: () async => [for (final r in await api.controls.filteredRequests()) if (r.status == 'pending') r],
        builder: (context, items, reload) {
          if (items.isEmpty) return emptyList('No filtered requests. Requests that skip your inbox appear here.');
          Future<void> decline(ConnectRequest r) async {
            try {
              await api.declineRequest(r.id);
              if (context.mounted) showAgoraSnack(context, 'Declined.');
            } catch (e) {
              if (context.mounted) showAgoraError(context, e, doing: 'decline');
            }
            await reload();
          }
          Future<void> accept(ConnectRequest r) async {
            try {
              final res = await api.acceptRequest(r.id);
              if (context.mounted) {
                await showModalBottomSheet<void>(context: context, isScrollControlled: true,
                  builder: (_) => InterviewSheet(interview: res.interview, otherUserId: r.fromUserId));
              }
            } catch (e) {
              if (context.mounted) showAgoraError(context, e, doing: 'accept');
            }
            await reload();
          }
          return ListView(children: [
            const HelpText('From people outside your choice, or people you restricted. No one was notified.',
              padding: EdgeInsets.all(16)),
            for (final r in items) ActionRow(below: true, title: UserName(userId: r.fromUserId),
              subtitle: Text([if (r.note.isNotEmpty) r.note, agoWords(r.createdAt)].join('\n')),
              onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(
                builder: (_) => ProfileScreen(userId: r.fromUserId))),
              actions: [
                FilledButton(key: Key('filtered-accept-${r.id}'), onPressed: () => accept(r),
                  child: const Text('Accept')),
                OutlinedButton(key: Key('filtered-decline-${r.id}'), onPressed: () => decline(r),
                  child: const Text('Decline')),
              ]),
          ]);
        }));
  }
}
