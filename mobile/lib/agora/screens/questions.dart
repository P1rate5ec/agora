import 'package:material_ui/material_ui.dart';

import '../api/questions.dart';
import '../services.dart';
import 'questions_ask.dart';
import 'questions_community.dart';
import 'questions_community_request.dart';
import 'questions_detail.dart';
import 'questions_widgets.dart';
import '../theme.dart';

const _sortLabels = {'hot': 'Hot', 'new': 'New', 'top': 'Top', 'controversial': 'Controversial',
  'unanswered': 'Unanswered'};
const _timeLabels = {'day': 'Today', 'week': 'Week', 'month': 'Month', 'year': 'Year', 'all': 'All time'};
const _scopeLabels = {'all': 'All', 'home': 'Home', 'following': 'Following', 'saved': 'Saved',
  'mine': 'Mine'};

/// Questions tab: Agora's open-questions forum. Filters (search, scope, sort,
/// communities) scroll with the list; picking a community (`c=`) shows its header;
/// "Ask" opens the ask form.
class QuestionsScreen extends StatefulWidget {
  const QuestionsScreen({super.key});

  @override
  State<QuestionsScreen> createState() => _QuestionsScreenState();
}

class _QuestionsScreenState extends State<QuestionsScreen> {
  String _scope = 'all';
  String _sort = 'hot';
  String _t = 'week';
  String? _community; // slug (`c=`)
  QuestionCommunity? _header; // the picked community, with rules once loaded
  String _q = '';
  final _search = TextEditingController();

  List<QuestionBrief> _items = const [];
  int? _next;
  bool _needsFields = false;
  bool _loading = false;
  Object? _error;
  int _seq = 0;
  List<QuestionCommunity> _rail = const [];
  bool _started = false;

  QuestionsClient get _api => AgoraScope.of(context).agora.questions;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_started) return;
    _started = true;
    _reload();
    _loadCommunities();
  }

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  Future<void> _loadCommunities() async {
    try {
      final c = await _api.communities();
      if (mounted) setState(() => _rail = c.rail);
    } catch (_) {
      // The community row is optional; the list still works.
    }
  }

  /// Filters by [c] (or clears the filter) and loads its header with rules.
  void _pick(QuestionCommunity? c) {
    _set(() { _community = c?.slug; _header = c; });
    if (c == null) return;
    _api.community(c.slug).then((full) {
      if (mounted && _community == full.slug) setState(() => _header = full);
    }, onError: (Object _) {
      // The header keeps the card it has.
    });
  }

  Future<void> _reload({bool more = false}) async {
    final seq = ++_seq;
    setState(() { _loading = true; if (!more) _error = null; });
    try {
      final page = await _api.list(scope: _scope, sort: _sort, t: _t, community: _community, q: _q,
        cursor: more ? (_next ?? 0) : 0);
      if (!mounted || seq != _seq) return;
      setState(() {
        _items = more ? [..._items, ...page.items] : page.items;
        _next = page.nextCursor;
        _needsFields = page.needsFields;
      });
    } catch (e) {
      if (mounted && seq == _seq) setState(() => _error = e);
    } finally {
      if (mounted && seq == _seq) setState(() => _loading = false);
    }
  }

  void _set(VoidCallback change) {
    setState(change);
    _reload();
  }

  Future<void> _open(QuestionBrief q) async {
    await openQuestion(context, q.id);
    if (mounted) await _reload();
  }

  Future<void> _ask() async {
    final h = _header;
    await Navigator.of(context).push(MaterialPageRoute<void>(
      builder: (_) => AskQuestionScreen(initialCommunity: h != null && h.approved ? h : null)));
    if (mounted) await _reload();
  }

  Future<void> _requestCommunity() async {
    await Navigator.of(context).push(MaterialPageRoute<void>(
      builder: (_) => const RequestCommunityScreen()));
    if (mounted) await _loadCommunities();
  }

  Widget _chips(List<Widget> chips) => SingleChildScrollView(
    scrollDirection: Axis.horizontal,
    padding: const EdgeInsets.symmetric(horizontal: 12),
    child: Row(children: [for (final c in chips) Padding(padding: const EdgeInsets.only(right: 6), child: c)]));

  Widget _filters(BuildContext context) {
    final header = _header;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(padding: const EdgeInsets.fromLTRB(12, 12, 12, 4), child: TextField(
        key: const Key('questions-search'), controller: _search, textInputAction: TextInputAction.search,
        decoration: InputDecoration(hintText: 'Search questions', prefixIcon: const Icon(Icons.search),
          suffixIcon: _q.isEmpty ? null : IconButton(tooltip: 'Clear search', icon: const Icon(Icons.close),
            onPressed: () { _search.clear(); _set(() => _q = ''); })),
        onSubmitted: (v) => _set(() => _q = v.trim()))),
      _chips([for (final e in _scopeLabels.entries) ChoiceChip(
        key: Key('scope-${e.key}'), label: Text(e.value), selected: _scope == e.key,
        onSelected: (_) => _set(() => _scope = e.key))]),
      _chips([for (final e in _sortLabels.entries) ChoiceChip(
        key: Key('sort-${e.key}'), label: Text(e.value), selected: _sort == e.key,
        onSelected: (_) => _set(() => _sort = e.key))]),
      if (_sort == 'top' || _sort == 'controversial') _chips([for (final e in _timeLabels.entries)
        ChoiceChip(key: Key('time-${e.key}'), label: Text(e.value), selected: _t == e.key,
          onSelected: (_) => _set(() => _t = e.key))]),
      _chips([
        ChoiceChip(key: const Key('community-all'), label: const Text('All communities'),
          selected: _community == null, onSelected: (_) => _pick(null)),
        for (final c in _rail) ChoiceChip(key: Key('community-${c.slug}'),
          label: Text(c.label), selected: _community == c.slug,
          onSelected: (_) => _pick(_community == c.slug ? null : c)),
        ActionChip(key: const Key('community-request'), avatar: const Icon(Icons.add, size: 16),
          label: const Text('Request a community'), onPressed: _requestCommunity),
      ]),
      if (header != null) CommunityHeader(key: ValueKey('header-${header.slug}'), community: header,
        onChanged: (c) { setState(() => _header = c); _loadCommunities(); }),
      const Divider(),
    ]);
  }

  Widget? _status() {
    if (_error != null) {
      return Padding(padding: const EdgeInsets.all(24), child: Column(children: [
        Text('Could not load: ${questionsError(_error!)}', textAlign: TextAlign.center),
        const SizedBox(height: 12),
        FilledButton(onPressed: _reload, child: const Text('Try again')),
      ]));
    }
    if (_loading && _items.isEmpty) {
      return const Padding(padding: EdgeInsets.all(32), child: Center(child: CircularProgressIndicator()));
    }
    if (_items.isEmpty) {
      return Padding(padding: const EdgeInsets.all(32), child: Text(
        _needsFields
          ? 'Home shows questions from your communities. Join one, or add fields to your profile.'
          : _scope == 'following' ? 'Questions you follow appear here.'
          : _scope == 'saved' ? 'Nothing saved yet. Tap Save on a question to keep it here. Only you see what you save.'
          : _scope == 'mine' ? 'Questions you ask appear here.'
          : _community != null ? 'No questions in a/$_community yet. Ask the first one.'
          : 'No questions here yet. Ask the first one.',
        textAlign: TextAlign.center));
    }
    return null;
  }

  @override
  Widget build(BuildContext context) {
    final status = _status();
    return Scaffold(
      floatingActionButton: FloatingActionButton.extended(key: const Key('ask-question'),
        heroTag: 'agora-questions-ask', // the Home tab has a FAB in the same IndexedStack
        onPressed: _ask, icon: const Icon(Icons.edit), label: const Text('Ask')),
      body: RefreshIndicator(onRefresh: _reload, child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: [
          _filters(context),
          ?status,
          for (final q in _items) ...[
            QuestionTile(key: ValueKey(q.id), question: q, onTap: () => _open(q),
              onCommunity: (c) => _pick(_rail.where((r) => r.slug == c.slug).firstOrNull ?? c)),
            const Divider(),
          ],
          if (_next != null) Padding(padding: const EdgeInsets.all(12), child: Center(child: TextButton(
            onPressed: _loading ? null : () => _reload(more: true), child: const Text('Load more')))),
          const SizedBox(height: 80),
        ])));
  }
}

/// One row: votes on the left, then communities, title, excerpt and counts.
class QuestionTile extends StatelessWidget {
  const QuestionTile({super.key, required this.question, required this.onTap, this.onCommunity});

  final QuestionBrief question;
  final VoidCallback onTap;
  final ValueChanged<QuestionCommunity>? onCommunity;

  @override
  Widget build(BuildContext context) {
    final q = question;
    final theme = Theme.of(context);
    final muted = TextStyle(color: theme.colorScheme.onSurfaceVariant, fontSize: AgoraBrand.readingSize);
    final api = AgoraScope.of(context).agora.questions;
    return InkWell(onTap: onTap, child: Padding(
      padding: const EdgeInsets.fromLTRB(4, 4, 4, 8),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        VoteControl(targetId: q.id, score: q.score, myVote: q.myVote,
          enabled: !q.mine && (q.status == 'open' || q.status == 'closed'),
          onVote: (v) => api.vote(q.id, v)),
        const SizedBox(width: 4),
        Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const SizedBox(height: 8),
          Wrap(spacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
            for (final c in q.communities) CommunityTag(c,
              onTap: onCommunity == null ? null : () => onCommunity!(c)),
            ...authorLabel(q.author, style: muted),
            Text(agoShort(q.createdAt), style: muted),
          ]),
          const SizedBox(height: 4),
          Text(q.title, style: theme.textTheme.titleMedium),
          if (q.excerpt.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 4),
            child: Text(q.excerpt, maxLines: 3, overflow: TextOverflow.ellipsis)),
          const SizedBox(height: 6),
          Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            Text('${q.answerCount} ${q.answerCount == 1 ? 'answer' : 'answers'}', style: muted),
            if (q.answered) const SolvedBadge(),
            if (q.status == 'closed') Text('closed', style: muted),
            if (q.audience == 'connections') Text('connections only', style: muted),
            if (q.groupName != null) Text('group: ${q.groupName}', style: muted),
            for (final t in q.tags) Text('#$t', style: muted),
          ]),
        ])),
        if (q.status == 'open' || q.status == 'closed' || q.saved) SaveQuestionButton(question: q),
      ])));
  }
}
