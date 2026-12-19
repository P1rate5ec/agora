import 'package:material_ui/material_ui.dart';

import '../api/care.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';

String _shortDay(DateTime? d) {
  if (d == null) return '';
  final l = d.toLocal();
  return '${l.year}-${l.month.toString().padLeft(2, '0')}-${l.day.toString().padLeft(2, '0')}';
}

String _words(String s) => s.isEmpty ? s : '${s[0].toUpperCase()}${s.substring(1)}'.replaceAll('_', ' ');

/// Safety (Settings): people you blocked, words you muted, reports you sent,
/// and anything Agora's moderators did to your account, with one appeal each.
class SafetyScreen extends StatelessWidget {
  const SafetyScreen({super.key});

  @override
  Widget build(BuildContext context) => DefaultTabController(length: 4, child: Scaffold(
    appBar: AppBar(title: const Text('Safety'), bottom: const TabBar(isScrollable: true, tabs: [
      Tab(text: 'Blocked'), Tab(text: 'Muted words'), Tab(text: 'My reports'), Tab(text: 'Decisions')])),
    body: const TabBarView(children: [_Blocked(), _MutedWords(), _MyReports(), _Decisions()])));
}

class _Blocked extends StatelessWidget {
  const _Blocked();

  @override
  Widget build(BuildContext context) {
    final care = AgoraScope.of(context).agora.care;
    return AgoraLoader<List<BlockedPerson>>(
      load: care.blocked,
      builder: (context, people, reload) => people.isEmpty
        ? emptyList('You have not blocked anyone. Block someone from their profile or any post.')
        : ListView(children: [for (final b in people) ListTile(
            title: Text(b.displayName),
            trailing: TextButton(key: Key('unblock-${b.userId}'), child: const Text('Unblock'),
              onPressed: () async {
                try {
                  await care.unblock(b.userId);
                } catch (e) {
                  if (context.mounted) showAgoraError(context, e, doing: 'unblock');
                }
                await reload();
              }))]));
  }
}

const _muteDurations = {'forever': 'Until I remove it', '1d': '1 day', '7d': '7 days', '30d': '30 days'};

class _MutedWords extends StatefulWidget {
  const _MutedWords();

  @override
  State<_MutedWords> createState() => _MutedWordsState();
}

class _MutedWordsState extends State<_MutedWords> {
  final _phrase = TextEditingController();
  String _duration = 'forever';
  int _version = 0;
  bool _busy = false;

  @override
  void dispose() {
    _phrase.dispose();
    super.dispose();
  }

  Future<void> _run(Future<void> Function() call, String doing) async {
    setState(() => _busy = true);
    try {
      await call();
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: doing);
    }
    if (mounted) setState(() { _busy = false; _version++; });
  }

  @override
  Widget build(BuildContext context) {
    final care = AgoraScope.of(context).agora.care;
    return Column(children: [
      Padding(padding: const EdgeInsets.fromLTRB(16, 12, 16, 0), child: Column(children: [
        const Text('Posts and replies with these words are hidden from your Home feed and alerts.'),
        TextField(key: const Key('mute-phrase'), controller: _phrase, maxLength: 100,
          decoration: const InputDecoration(labelText: 'Word or phrase')),
        Row(children: [
          Expanded(child: DropdownButton<String>(isExpanded: true, value: _duration,
            items: [for (final e in _muteDurations.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
            onChanged: (v) => setState(() => _duration = v ?? 'forever'))),
          const SizedBox(width: 12),
          FilledButton(key: const Key('mute-add'), onPressed: _busy ? null : () {
            final p = _phrase.text.trim();
            if (p.isEmpty) return;
            _run(() async {
              await care.muteWord(p, duration: _duration);
              _phrase.clear();
            }, 'mute that');
          }, child: const Text('Mute')),
        ]),
      ])),
      Expanded(child: AgoraLoader<List<MutedWord>>(
        key: ValueKey(_version),
        load: care.mutedWords,
        builder: (context, words, _) => words.isEmpty
          ? emptyList('No muted words.')
          : ListView(children: [for (final w in words) ListTile(
              title: Text(w.phrase),
              subtitle: Text(w.expiresAt == null ? 'Until you remove it' : 'Until ${_shortDay(w.expiresAt)}'),
              trailing: IconButton(tooltip: 'Remove', icon: const Icon(Icons.close_rounded),
                onPressed: _busy ? null : () => _run(() => care.unmuteWord(w.id), 'remove that')))]))),
    ]);
  }
}

class _MyReports extends StatelessWidget {
  const _MyReports();

  @override
  Widget build(BuildContext context) => AgoraLoader<List<MyReport>>(
    load: AgoraScope.of(context).agora.care.myReports,
    builder: (context, reports, _) => reports.isEmpty
      ? emptyList('Reports you send appear here with their status.')
      : ListView(children: [for (final r in reports) ListTile(
          title: Text('${_words(r.kind)}: ${_words(r.reason)}'),
          subtitle: Text([_words(r.status), if (r.outcome != null) _words(r.outcome!), _shortDay(r.createdAt)]
            .where((s) => s.isNotEmpty).join(' · ')))]));
}

class _Decisions extends StatelessWidget {
  const _Decisions();

  Future<void> _appeal(BuildContext context, ActionOnMe a, Future<void> Function() reload) async {
    final text = TextEditingController();
    final send = await showDialog<bool>(context: context, builder: (c) => AlertDialog(
      title: const Text('Ask for a second look'),
      content: TextField(key: const Key('appeal-text'), controller: text, maxLines: 5, maxLength: 4000,
        decoration: const InputDecoration(
          hintText: 'Say why you think this decision is wrong. You can appeal each decision once.')),
      actions: [
        TextButton(onPressed: () => Navigator.pop(c), child: const Text('Cancel')),
        FilledButton(key: const Key('appeal-send'), onPressed: () => Navigator.pop(c, true),
          child: const Text('Send')),
      ]));
    if (send != true || !context.mounted) return;
    try {
      await AgoraScope.of(context).agora.care.appeal(a.id, text.text.trim());
    } catch (e) {
      if (context.mounted) showAgoraError(context, e, doing: 'send your appeal');
    }
    await reload();
  }

  @override
  Widget build(BuildContext context) => AgoraLoader<List<ActionOnMe>>(
    load: AgoraScope.of(context).agora.care.actionsOnMe,
    builder: (context, actions, reload) => actions.isEmpty
      ? emptyList('No moderator decisions about your account or posts.')
      : ListView(children: [for (final a in actions) ListTile(
          isThreeLine: true,
          title: Text('${_words(a.kind)}${a.active ? '' : ' (ended)'}'),
          subtitle: Text([
            'Reason: ${_words(a.reasonCategory)}${a.reason.isEmpty ? '' : '. ${a.reason}'}',
            if (a.appealStatus != null) 'Appeal: ${_words(a.appealStatus!)}'
              '${a.appealNote == null || a.appealNote!.isEmpty ? '' : '. ${a.appealNote}'}',
            _shortDay(a.createdAt),
          ].where((s) => s.isNotEmpty).join('\n')),
          trailing: a.appealStatus == null
            ? TextButton(key: Key('appeal-${a.id}'), child: const Text('Appeal'),
                onPressed: () => _appeal(context, a, reload))
            : null)]));
}

/// Where you are signed in (Settings > Security). No addresses are shown or stored here.
class SessionsScreen extends StatelessWidget {
  const SessionsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final care = AgoraScope.of(context).agora.care;
    return Scaffold(
      appBar: AppBar(title: const Text('Where you are signed in')),
      body: AgoraLoader<List<SignInSession>>(
        load: care.sessions,
        builder: (context, sessions, reload) => sessions.isEmpty
          ? emptyList('No sessions to show.')
          : ListView(children: [
              const Padding(padding: EdgeInsets.all(16), child: Text(
                'End any session you do not recognise, then change your password on the website.')),
              for (final s in sessions) ListTile(
                leading: const Icon(Icons.devices_rounded),
                title: Text(s.device.isEmpty ? 'A device' : s.device),
                subtitle: Text(s.current ? 'This session'
                  : 'Last active ${_shortDay(s.lastActiveAt ?? s.startedAt)}'),
                trailing: s.current ? null : TextButton(key: Key('end-${s.id}'), child: const Text('End'),
                  onPressed: () async {
                    try {
                      await care.endSession(s.id);
                    } catch (e) {
                      if (context.mounted) showAgoraError(context, e, doing: 'end that session');
                    }
                    await reload();
                  })),
            ])));
  }
}
