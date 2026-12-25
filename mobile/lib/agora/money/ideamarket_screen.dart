import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart' show AgoraApiException;
import '../features/launch_features.dart';
import '../services.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/parts.dart';
import 'idea_form.dart';
import 'idea_match_screen.dart';
import 'idea_screen.dart';
import 'ideamarket_api.dart';
import 'ideamarket_words.dart';
import 'kit.dart';
import 'paged_list.dart';

/// Idea Market: sealed ideas that look for someone to build them. Ideas, Mine, Matches, My scores.
class IdeaMarketScreen extends StatelessWidget {
  const IdeaMarketScreen({super.key});

  @override
  Widget build(BuildContext context) => const FeatureGate(feature: Feature.ideaMarket, title: 'Idea Market',
    child: _Market());
}

class _Market extends StatefulWidget {
  const _Market();

  @override
  State<_Market> createState() => _MarketState();
}

class _MarketState extends State<_Market> {
  /// Grows after a new idea, so the lists load again.
  int _posted = 0;

  @override
  Widget build(BuildContext context) => DefaultTabController(length: 4, child: Scaffold(
    appBar: AppBar(title: const Text('Idea Market'), actions: [IconButton(tooltip: 'New idea',
      icon: const AgoraGlyph('write'), onPressed: () async {
        final id = await Navigator.of(context).push(MaterialPageRoute<String>(builder: (_) => const IdeaFormScreen()));
        if (id == null || !context.mounted) return;
        setState(() => _posted++);
        await openScreen(context, IdeaScreen(ideaId: id));
      })], bottom: const TabBar(isScrollable: true, tabAlignment: TabAlignment.start, tabs: [Tab(text: 'Ideas'),
        Tab(text: 'Mine'), Tab(text: 'Matches'), Tab(text: 'My scores')])),
    body: TabBarView(children: [_Browse(key: ValueKey('b$_posted')), _Mine(key: ValueKey('m$_posted')),
      const _Matches(), const _Scores()])));
}

IdeaMarketApi _api(BuildContext context) => IdeaMarketApi(AgoraScope.of(context).agora.http);

class _Browse extends StatefulWidget {
  const _Browse({super.key});

  @override
  State<_Browse> createState() => _BrowseState();
}

class _BrowseState extends State<_Browse> with AutomaticKeepAliveClientMixin {
  Timer? _wait;
  String _q = '', _sort = 'new';
  bool _forMe = false, _matching = true;

  @override
  bool get wantKeepAlive => true;

  @override
  void dispose() {
    _wait?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final api = _api(context);
    final names = Names(AgoraScope.of(context));
    return PagedList<Idea>(query: (_q, _forMe, _sort),
      load: (cursor) async {
        final (items, next, matching) = await api.ideas(q: _q, forMe: _forMe, sort: _sort, cursor: cursor);
        if (mounted && matching != _matching) setState(() => _matching = matching);
        return (items, next);
      },
      header: [
        Padding(padding: const EdgeInsets.fromLTRB(16, 16, 16, 8), child: TextFormField(maxLength: 200,
          textInputAction: TextInputAction.search,
          decoration: const InputDecoration(labelText: 'Search titles and teasers', counterText: ''),
          onChanged: (t) {
            _wait?.cancel();
            _wait = Timer(const Duration(milliseconds: 350), () => setState(() => _q = t.trim()));
          })),
        Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: Wrap(spacing: 8, children: [
          for (final v in const [false, true]) ChoiceChip(label: Text(v ? 'In my fields' : 'All'), selected: _forMe == v,
            onSelected: (_) => setState(() => _forMe = v)),
        ])),
        Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: DropdownButtonFormField<String>(
          initialValue: _sort, isExpanded: true, decoration: const InputDecoration(labelText: 'Order'), items: const [
            DropdownMenuItem(value: 'new', child: Text('Newest first')),
            DropdownMenuItem(value: 'score', child: Text('Best scored first')),
          ], onChanged: (v) => setState(() => _sort = v ?? 'new'))),
        if (!_matching) const HelpText('You can post, read and score ideas. Matching with builders is not open yet.'),
      ],
      empty: _forMe ? const EmptyNote(glyph: 'search', title: 'Nothing matches',
          text: 'Ideas show here when they share a field with your profile.')
        : _q.isNotEmpty ? const EmptyNote(glyph: 'search', title: 'Nothing matches', text: 'Try other words.')
        : const EmptyNote(glyph: 'market', title: 'No ideas yet',
            text: 'Seal the first one. It stays private until you post it, and then others see a title and a teaser.'),
      row: (_, i, reload) => IdeaRow(i, names: names, reload: reload));
  }
}

class IdeaRow extends StatelessWidget {
  const IdeaRow(this.idea, {super.key, required this.names, required this.reload, this.own = false});

  final Idea idea;
  final Names names;
  final bool own;
  final Future<void> Function() reload;

  @override
  Widget build(BuildContext context) {
    final i = idea, n = i.scores.count;
    final terms = termsShort(i.terms);
    final quiet = Text(terms);
    return RowCard(title: i.title, text: i.teaser, tags: [
      if (i.status != 'sealed') StateTag(ideaStatus(i.status)),
      for (final f in i.fields.take(4)) StateTag(f),
      Text(n == 0 ? 'Not scored yet'
        : '${(i.scores.of('overall') ?? 0).toStringAsFixed(1)} of 5 ($n score${n == 1 ? '' : 's'})'),
    ], footer: own || i.mine || i.ownerId.isEmpty ? quiet : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      NameText(names: names, id: i.ownerId, before: 'From '), quiet]),
      onTap: () async {
        await openScreen(context, IdeaScreen(ideaId: i.id));
        await reload();
      });
  }
}

class _Mine extends StatelessWidget {
  const _Mine({super.key});

  @override
  Widget build(BuildContext context) {
    final api = _api(context);
    final names = Names(AgoraScope.of(context));
    return PagedList<Idea>(load: (cursor) async {
      final (items, next, _) = await api.ideas(mine: true, cursor: cursor);
      return (items, next);
    }, empty: const EmptyNote(glyph: 'imagine', title: 'You have no ideas here yet', text: 'Seal it first: '
      'nobody else sees it. Post it when you want people in the field to score the teaser, or someone to build it.'),
      row: (_, i, reload) => IdeaRow(i, names: names, reload: reload, own: true));
  }
}

class MatchRow extends StatelessWidget {
  const MatchRow(this.match, {super.key, required this.names, required this.reload, this.onIdeaPage = false});

  final IdeaMatch match;
  final Names names;
  final bool onIdeaPage;
  final Future<void> Function() reload;

  @override
  Widget build(BuildContext context) => RowCard(title: match.idea?.title ?? 'Idea', text: onIdeaPage ? match.pitch : null,
    tags: [if (matchYourTurn(match)) const StateTag('Your turn', accent: true), StateTag(matchStatus(match))],
    footer: NameText(names: names, id: match.otherId, before: match.owner ? 'Builder: ' : 'Originator: '),
    onTap: () async {
      await openScreen(context, IdeaMatchScreen(matchId: match.id));
      await reload();
    });
}

class _Matches extends StatelessWidget {
  const _Matches();

  @override
  Widget build(BuildContext context) {
    final api = _api(context);
    final names = Names(AgoraScope.of(context));
    return PagedList<IdeaMatch?>(load: (_) async {
      try {
        final all = await api.matches();
        return (<IdeaMatch?>[for (final m in all) if (matchYourTurn(m)) m,
          for (final m in all) if (!matchYourTurn(m)) m], null);
      } on AgoraApiException catch (e) {
        // Matching has a switch of its own; while it is off its routes do not exist.
        if (e.statusCode == 404) return (const <IdeaMatch?>[null], null);
        rethrow;
      }
    }, empty: const EmptyNote(glyph: 'bond', title: 'No matches yet',
        text: 'A match starts when a builder offers to build an idea, or an originator invites one.'),
      row: (_, m, reload) => m == null
        ? const EmptyNote(glyph: 'wait', title: 'Matching is not open yet', text: 'You can post, read and score ideas.')
        : MatchRow(m, names: names, reload: reload));
  }
}

class _Scores extends StatelessWidget {
  const _Scores();

  @override
  Widget build(BuildContext context) {
    final api = _api(context);
    return PagedList<(Idea, IdeaScore)>(load: (_) async => (await api.scoresGiven(), null),
      empty: const EmptyNote(glyph: 'star', title: 'You have not scored an idea',
        text: 'You can score ideas in the fields on your profile.'),
      row: (context, row, reload) {
        final (i, s) = row;
        return RowCard(title: i.title, tags: [if (!s.current) const StateTag('Changed since', accent: true)],
          text: s.current ? null : 'The teaser was rewritten, so your score no longer counts. Open it to score again.',
          footer: Text('Novelty ${s.novelty}, specificity ${s.specificity}, feasibility ${s.feasibility}'),
          onTap: () async {
            await openScreen(context, IdeaScreen(ideaId: i.id));
            await reload();
          });
      });
  }
}
