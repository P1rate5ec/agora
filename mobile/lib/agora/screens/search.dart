import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/care.dart';
import '../services.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/errors.dart';
import 'find_groups.dart';
import 'profile.dart';
import 'questions_detail.dart';

/// One search box for people, groups and questions (`GET /v1/search`). The
/// server applies visibility, blocks and its own limits; the phone shows what
/// it returns and nothing else.
class SearchScreen extends StatefulWidget {
  const SearchScreen({super.key});

  @override
  State<SearchScreen> createState() => _SearchScreenState();
}

const _types = {'people': 'People', 'groups': 'Groups', 'questions': 'Questions'};
const _typeGlyphs = {'people': 'person', 'groups': 'group', 'questions': 'question'};

/// The server ignores shorter queries (search/service.py MIN_QUERY).
const searchMinLength = 3;

/// Two Chinese, Japanese or Korean characters are a whole word (search/text.py cjk_word).
final _cjkWord = RegExp(r'^[々\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uac00-\ud7a3\u{20000}-\u{323af}]{2,}$',
  unicode: true);

/// Whether the server would search this (trimmed) text.
bool searchable(String q) => q.runes.length >= searchMinLength || _cjkWord.hasMatch(q);

class _SearchScreenState extends State<SearchScreen> {
  final _q = TextEditingController();
  Timer? _debounce;
  String _type = 'people';
  int _run = 0;
  bool _loading = false;
  Object? _error;
  List<SearchHit>? _hits;

  @override
  void dispose() {
    _debounce?.cancel();
    _q.dispose();
    super.dispose();
  }

  void _changed() {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 350), _search);
  }

  Future<void> _search() async {
    final q = _q.text.trim();
    final run = ++_run;
    if (!searchable(q)) {
      setState(() { _hits = null; _error = null; _loading = false; });
      return;
    }
    setState(() { _loading = true; _error = null; });
    try {
      final hits = await AgoraScope.of(context).agora.care.search(q, type: _type);
      if (!mounted || run != _run) return; // a newer search has started
      setState(() { _hits = hits; _loading = false; });
    } catch (e) {
      if (!mounted || run != _run) return;
      setState(() { _error = e; _loading = false; });
    }
  }

  void _open(SearchHit h) {
    final Widget? screen = switch (h.type) {
      'people' => ProfileScreen(userId: h.id),
      'questions' => QuestionDetailScreen(questionId: h.id),
      'groups' => FindGroupsScreen(initialQuery: h.title),
      _ => null,
    };
    if (screen != null) Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => screen));
  }

  Widget _results() {
    if (_error != null) return AgoraErrorState(error: _error!, title: "Couldn't search", onRetry: _search);
    if (_loading && _hits == null) return const Center(child: CircularProgressIndicator());
    final hits = _hits;
    if (hits == null) {
      return const _Hint('Type at least 3 letters, or 2 in Chinese, Japanese or Korean. Search finds what people chose to show.');
    }
    if (hits.isEmpty) return const _Hint('Nothing found. Try other words.');
    return ListView(children: [
      if (_loading) const LinearProgressIndicator(),
      for (final h in hits) ListTile(
        leading: AgoraGlyph(_typeGlyphs[h.type] ?? 'search'),
        title: Text(h.title, maxLines: 2, overflow: TextOverflow.ellipsis),
        subtitle: h.snippet.isEmpty ? null : Text(h.snippet, maxLines: 2, overflow: TextOverflow.ellipsis),
        onTap: () => _open(h)),
    ]);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: TextField(key: const Key('search-box'), controller: _q, autofocus: true,
      textInputAction: TextInputAction.search, onChanged: (_) => _changed(), onSubmitted: (_) => _search(),
      decoration: const InputDecoration(hintText: 'Search Agora', border: InputBorder.none))),
    body: Column(children: [
      Padding(padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        child: SegmentedButton<String>(
          segments: [for (final e in _types.entries) ButtonSegment(value: e.key, label: Text(e.value))],
          selected: {_type}, showSelectedIcon: false,
          onSelectionChanged: (s) { setState(() => _type = s.first); _search(); })),
      Expanded(child: _results()),
    ]));
}

class _Hint extends StatelessWidget {
  const _Hint(this.text);

  final String text;

  @override
  Widget build(BuildContext context) => Center(child: Padding(padding: const EdgeInsets.all(32),
    child: Text(text, textAlign: TextAlign.center,
      style: TextStyle(color: Theme.of(context).colorScheme.onSurfaceVariant))));
}
