import 'package:material_ui/material_ui.dart';

import '../api/matching.dart';
import '../features/feature_parts.dart';
import '../features/web_tools.dart' show openWebPage;
import '../push/push.dart' show AgoraTab;
import '../services.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'papers.dart';
import 'privacy.dart';
import 'profile_edit.dart';

/// Discover with nobody left to show: why, and what helps. The words are the server's
/// (`GET /v1/matching/empty-state`), the same as on the web. When it cannot be read, one sentence that is always true.
class DiscoverEmpty extends StatefulWidget {
  const DiscoverEmpty({super.key, required this.onReload});

  final Future<void> Function() onReload;

  @override
  State<DiscoverEmpty> createState() => _DiscoverEmptyState();
}

class _DiscoverEmptyState extends State<DiscoverEmpty> {
  MatchEmptyState? _state;
  bool _asked = false, _failed = false, _busy = false;

  static const _glyphs = {'open_profile': 'private', 'complete_profile': 'write', 'undo_skips': 'again',
    'new_fit_notice': 'bell', 'communities': 'group', 'questions': 'question'};

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_asked) return;
    _asked = true;
    _load();
  }

  Future<void> _load() async {
    try {
      final s = await AgoraScope.of(context).agora.matching.emptyState();
      if (mounted) setState(() { _state = s; _failed = false; });
    } catch (_) {
      if (mounted) setState(() => _failed = true);
    }
  }

  Future<void> _again() async {
    await widget.onReload();
    if (mounted) await _load();
  }

  Future<void> _run(Future<void> Function() call, String done) async {
    setState(() => _busy = true);
    final ok = await act(context, call, done: done);
    if (mounted) setState(() => _busy = false);
    if (ok && mounted) await _again();
  }

  /// What a step does here; null for one this version does not know, which is then left out.
  VoidCallback? _action(EmptyStep s) {
    final matching = AgoraScope.of(context).agora.matching;
    Future<void> open(Widget w) async {
      await openScreen<Object?>(context, w);
      if (mounted) await _again();
    }
    return switch (s.kind) {
      'undo_skips' => () => _run(matching.unskipAll, 'They are back in your list.'),
      'new_fit_notice' => () => _run(() => matching.setNewFit(true), 'We will tell you, once a week at most.'),
      'open_profile' => () => open(const VisibilityScreen()),
      'complete_profile' when s.path == '/settings/papers' => () => open(const PapersScreen()),
      'complete_profile' => () => act(context, () async {
        final me = await AgoraScope.of(context).agora.myProfile();
        if (mounted) await open(EditProfileScreen(profile: me));
      }, doing: 'open your profile'),
      'communities' || 'questions' => () => AgoraScope.of(context).push.openTab(AgoraTab.questions),
      _ when s.path != null => () => openWebPage(context, s.path!),
      _ => null,
    };
  }

  @override
  Widget build(BuildContext context) {
    final s = _state;
    if (s == null && !_failed) {
      return const Padding(padding: EdgeInsets.all(48),
        child: Center(child: CircularProgressIndicator(semanticsLabel: 'Loading')));
    }
    final reload = s?.steps.where((e) => e.kind == 'show_more' || e.kind == 'check_again').firstOrNull;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      EmptyNote(title: s?.title ?? 'Nobody new right now',
        text: s?.text ?? 'Papers and topics on your profile give the suggestions more to work with.'),
      if (s != null && s.facts.isNotEmpty) Padding(padding: const EdgeInsets.symmetric(horizontal: 24),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [for (final f in s.facts) Quiet(f)])),
      Center(child: Padding(padding: const EdgeInsets.only(top: 8), child: BusyButton(reload?.label ?? 'Check again',
        key: const Key('discover-again'), onPressed: _again))),
      if (s != null) ...[
        const SectionTitle('What you can do now'),
        for (final e in s.steps) if (e != reload) if (_action(e) case final VoidCallback go) ListTile(
          key: Key('empty-${e.kind}'), enabled: !_busy, leading: AgoraGlyph(_glyphs[e.kind] ?? 'point'),
          title: Text(e.label), subtitle: e.hint.isEmpty ? null : Text(e.hint), onTap: go),
      ],
    ]);
  }
}

/// People saved for later (`GET /v1/matching/saved`).
class SavedPeopleScreen extends StatelessWidget {
  const SavedPeopleScreen({super.key, required this.onOpen});

  final void Function(BuildContext context, String userId) onOpen;

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    return Scaffold(appBar: AppBar(title: const Text('Saved people')), body: AgoraLoader(load: api.saved,
      builder: (context, people, reload) => ListView(padding: const EdgeInsets.only(bottom: 32), children: [
        if (people.isEmpty) const EmptyNote(title: 'Nobody saved yet', text: 'Save a suggestion to come back to it here.'),
        for (final p in people) ListTile(title: Text(p.displayName),
          subtitle: p.fields.isEmpty ? null : Text(p.fields.join(' · ')),
          trailing: IconButton(tooltip: 'Remove ${p.displayName} from saved', icon: const Icon(Icons.bookmark_remove_outlined),
            onPressed: () async {
              if (await act(context, () => api.matching.unsave(p.userId), done: 'Removed')) await reload();
            }),
          onTap: () => onOpen(context, p.userId)),
      ])));
  }
}
