import 'package:material_ui/material_ui.dart';

import '../api/agora_client.dart';
import '../api/agora_models.dart';
import '../api/matching.dart';
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/member_avatar.dart';
import '../widgets/errors.dart';
import '../widgets/parts.dart';
import 'connect_dialog.dart';
import 'discover_empty.dart';
import 'match_questions.dart';
import 'profile.dart';

/// Discover: one suggestion card at a time, swipe right to save, left to
/// skip, or press Connect to send a request with a short note. Below the card, only when the server offers them:
/// people the member already publishes with, and the matching questions.
class DiscoverScreen extends StatefulWidget {
  const DiscoverScreen({super.key});

  @override
  State<DiscoverScreen> createState() => _DiscoverScreenState();
}

class _DiscoverScreenState extends State<DiscoverScreen> {
  List<MatchSuggestion>? _cards;
  Object? _error;
  bool _loading = false;

  /// Both optional: nothing shows while they load, when they fail and when the server has them switched off.
  List<MatchSuggestion> _colleagues = const [];
  MatchAnswers? _answers;
  final _scroll = ScrollController();

  AgoraClient get _api => AgoraScope.of(context).agora;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_cards == null && !_loading) _refresh();
  }

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  Future<void> _refresh() async {
    final matching = _api.matching;
    void quietly<T>(Future<T> f, void Function(T) take) => f.then((v) {
      if (mounted) setState(() => take(v));
    }, onError: (Object _) {});
    quietly(matching.colleagues(), (v) => _colleagues = v);
    quietly(matching.answers(), (v) => _answers = v);
    await _load();
  }

  Future<void> _load() async {
    setState(() { _loading = true; _error = null; });
    try {
      final cards = await _api.suggestions(limit: 20);
      if (!mounted) return;
      setState(() => _cards = cards);
    } catch (e) {
      if (!mounted) return;
      if (_cards != null) showAgoraError(context, e, doing: 'load suggestions');
      setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  void _pop(MatchSuggestion card) {
    setState(() => _cards = [...?_cards]..remove(card));
    if (_scroll.hasClients) _scroll.jumpTo(0); // the next card, from its top
  }

  Future<void> _act(MatchSuggestion card, Future<void> Function() call, String done,
      {void Function(BuildContext, Object) failed = showAgoraError, Future<void> Function()? undo}) async {
    _pop(card);
    try {
      await call();
      if (!mounted) return;
      if (undo == null) return showAgoraSnack(context, done);
      ScaffoldMessenger.of(context)..hideCurrentSnackBar()..showSnackBar(SnackBar(content: Text(done), persist: false,
        action: SnackBarAction(label: 'Undo', onPressed: () => _undo(card, undo))));
    } catch (e) {
      if (!mounted) return;
      failed(context, e);
      setState(() => _cards = [card, ...?_cards]);
    }
  }

  /// The card comes back once the server took the skip or save back.
  Future<void> _undo(MatchSuggestion card, Future<void> Function() call) async {
    if (!mounted) return;
    try {
      await call();
      if (mounted) setState(() => _cards = [card, for (final c in _cards ?? const <MatchSuggestion>[]) if (c.userId != card.userId) c]);
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: 'undo that');
    }
  }

  Future<void> skip(MatchSuggestion c) => _act(c, () => _api.skipSuggestion(c.userId), 'Skipped ${c.displayName}',
    undo: () => _api.matching.unskip(c.userId));

  Future<void> save(MatchSuggestion c) => _act(c, () => _api.saveSuggestion(c.userId), 'Saved ${c.displayName}',
    undo: () => _api.matching.unsave(c.userId));

  Future<void> connect(MatchSuggestion c) async {
    final draft = await showDialog<ConnectDraft>(context: context,
      builder: (_) => ConnectNoteDialog(name: c.displayName));
    if (draft == null || !mounted) return;
    await _act(c, () => _api.sendRequest(c.userId, note: draft.note, proposedTime: draft.time),
      'Request sent to ${c.displayName}', failed: showSendRequestError);
  }

  @override
  Widget build(BuildContext context) {
    if (_loading && _cards == null) return const Center(child: CircularProgressIndicator());
    if (_error != null && _cards == null) {
      return AgoraErrorState(error: _error!, onRetry: _load, title: "Couldn't load suggestions");
    }
    final card = _cards?.firstOrNull;
    return Column(children: [
      Expanded(child: RefreshIndicator(onRefresh: _refresh, child: ListView(controller: _scroll,
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.only(bottom: 24), children: [
          if (card == null) DiscoverEmpty(onReload: _load) else Padding(
            padding: const EdgeInsets.all(16),
            child: Dismissible(
              key: ValueKey('match-${card.userId}'),
              onDismissed: (dir) => dir == DismissDirection.startToEnd ? save(card) : skip(card),
              background: const _SwipeHint(icon: Icons.bookmark, label: 'Save', left: true),
              secondaryBackground: const _SwipeHint(icon: Icons.close, label: 'Skip', left: false),
              child: MatchCard(suggestion: card, onOpen: () => _openProfile(card.userId)))),
          if (_colleagues.isNotEmpty) ...[
            const SectionTitle('People you already publish with'),
            const HelpText('On Agora and not yet connected to you. Open a profile to connect.'),
            for (final c in _colleagues) ListTile(key: Key('colleague-${c.userId}'),
              leading: MemberAvatar(userId: c.userId, name: c.displayName),
              title: Text(c.displayName), subtitle: c.headline.isEmpty ? null : Text(c.headline),
              trailing: const Icon(Icons.chevron_right), onTap: () => _openProfile(c.userId)),
          ],
          const Divider(),
          ListTile(key: const Key('saved-people'), title: const Text('Saved people'),
            subtitle: const Text('The suggestions you kept for later'), trailing: const Icon(Icons.chevron_right),
            onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => SavedPeopleScreen(
              onOpen: (context, id) => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => ProfileScreen(userId: id))))))),
          if (_answers case final answers? when answers.enabled) ...[
            ListTile(key: const Key('match-questions'), title: const Text(matchQuestionsTitle),
              subtitle: const Text('Optional questions. You choose, for each one, whether anybody can see your answer.'),
              trailing: const Icon(Icons.chevron_right), onTap: _questions),
          ],
        ]))),
      if (card != null) Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
        child: Wrap(alignment: WrapAlignment.spaceEvenly, spacing: 8, runSpacing: 8, children: [
          OutlinedButton.icon(key: const Key('discover-skip'), onPressed: () => skip(card),
            icon: const Icon(Icons.close), label: const Text('Skip')),
          OutlinedButton.icon(key: const Key('discover-save'), onPressed: () => save(card),
            icon: const Icon(Icons.bookmark_border), label: const Text('Save')),
          FilledButton.icon(key: const Key('discover-connect'), onPressed: () => connect(card),
            icon: const Icon(Icons.handshake_outlined), label: const Text('Connect')),
        ])),
    ]);
  }

  void _openProfile(String userId) => Navigator.of(context).push(
    MaterialPageRoute<void>(builder: (_) => ProfileScreen(userId: userId)));

  Future<void> _questions() async {
    final saved = await Navigator.of(context).push(MaterialPageRoute<MatchAnswers>(
      builder: (_) => MatchQuestionsScreen(answers: _answers!)));
    if (saved == null || !mounted) return;
    setState(() => _answers = saved);
    showAgoraSnack(context, 'Saved. Your suggestions will take it into account.');
    await _load();
  }
}

class MatchCard extends StatelessWidget {
  const MatchCard({super.key, required this.suggestion, this.onOpen});

  final MatchSuggestion suggestion;
  final VoidCallback? onOpen;

  @override
  Widget build(BuildContext context) {
    final s = suggestion;
    final theme = Theme.of(context);
    return Card(
      elevation: 2,
      child: InkWell(onTap: onOpen, child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            MemberAvatar(userId: s.userId, name: s.displayName, size: 56),
            const SizedBox(width: 12),
            Expanded(child: Text(s.displayName, style: theme.textTheme.headlineSmall)),
          ]),
          const SizedBox(height: 4),
          if (s.headline.isNotEmpty) Text(s.headline, style: theme.textTheme.bodyMedium),
          if (s.fields.isNotEmpty) Text(s.fields.join(' · '), style: theme.textTheme.bodyMedium),
          if (s.crossField) Padding(padding: const EdgeInsets.only(top: 8),
            child: Align(alignment: Alignment.centerLeft,
              child: Chip(avatar: const Icon(Icons.call_split, size: 16),
                label: const Text('Cross-field match')))),
          const SizedBox(height: 16),
          Text('Why you match', style: theme.textTheme.titleSmall),
          const SizedBox(height: 4),
          Text(s.why.isNotEmpty ? s.why : 'Similar research interests'),
          if (s.evidence.isNotEmpty) Semantics(container: true, label: 'What this is based on', child: Padding(
            padding: const EdgeInsets.only(top: 8), child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              for (final e in s.evidence) Padding(padding: const EdgeInsets.only(bottom: 4),
                child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  const ExcludeSemantics(child: Text('•  ')),
                  Expanded(child: Text(e.text, style: theme.textTheme.bodyMedium)),
                ])),
            ]))),
          if (s.sharedMethods.isNotEmpty) ...[
            const SizedBox(height: 12),
            Text('Shared methods', style: theme.textTheme.titleSmall),
            Wrap(spacing: 6, children: [for (final m in s.sharedMethods) Chip(label: Text(m))]),
          ],
          if (s.sharedTopics.isNotEmpty) ...[
            const SizedBox(height: 12),
            Text('Shared topics', style: theme.textTheme.titleSmall),
            Wrap(spacing: 6, children: [for (final t in s.sharedTopics) Chip(label: Text(t))]),
          ],
        ]))));
  }
}

class _SwipeHint extends StatelessWidget {
  const _SwipeHint({required this.icon, required this.label, required this.left});

  final IconData icon;
  final String label;
  final bool left;

  @override
  Widget build(BuildContext context) => Container(
    alignment: left ? Alignment.centerLeft : Alignment.centerRight,
    padding: const EdgeInsets.symmetric(horizontal: 24),
    child: Column(mainAxisSize: MainAxisSize.min, children: [Icon(icon, size: 40), Text(label)]));
}
