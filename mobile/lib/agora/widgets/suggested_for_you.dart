import 'package:material_ui/material_ui.dart';

import '../api/feed_models.dart';
import '../screens/groups.dart';
import '../screens/profile.dart';
import '../services.dart';
import 'errors.dart';
import 'loader.dart';
import 'member_avatar.dart';
import 'parts.dart';
import 'post_tile.dart' show showFeedError;

/// "Suggested for you" on Home: people to follow and discussion groups to join. Nothing at all while it loads, when
/// it fails and when there is nothing to suggest: the posts are what Home is for.
class SuggestedForYou extends StatefulWidget {
  const SuggestedForYou({super.key});

  @override
  State<SuggestedForYou> createState() => _SuggestedForYouState();
}

class _SuggestedForYouState extends State<SuggestedForYou> with AutomaticKeepAliveClientMixin {
  FeedSuggestions _all = const FeedSuggestions();

  /// Known follow states; a person without one has no button yet.
  Map<String, bool> _follows = {};
  final Set<String> _busy = {};
  final Set<String> _asked = {};
  bool _started = false;

  @override
  bool get wantKeepAlive => true; // scrolling past it must not ask the server again

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_started) return;
    _started = true;
    _load();
  }

  Future<void> _load() async {
    final feed = AgoraScope.of(context).agora.feed;
    try {
      final all = await feed.suggestions();
      if (!mounted) return;
      setState(() => _all = all);
      if (all.people.isEmpty) return;
      final follows = await feed.following([for (final p in all.people) p.userId]);
      if (mounted) setState(() => _follows = {...follows});
    } catch (_) {
      // Left out.
    }
  }

  Future<void> _follow(SuggestedPerson p) async {
    final api = AgoraScope.of(context).agora;
    final was = _follows[p.userId]!;
    setState(() { _follows[p.userId] = !was; _busy.add(p.userId); });
    try {
      await (was ? api.unfollowOnFeed(p.userId) : api.followOnFeed(p.userId));
    } catch (e) {
      if (!mounted) return;
      setState(() => _follows[p.userId] = was);
      showFeedError(context, e, doing: 'update the follow');
    } finally {
      if (mounted) setState(() => _busy.remove(p.userId));
    }
  }

  Future<void> _join(SuggestedGroup g) async {
    final api = AgoraScope.of(context).agora;
    setState(() => _busy.add(g.id));
    try {
      if (g.statusId case final String post) {
        final id = await api.feed.discuss(post) ?? g.id;
        if (mounted) _push(GroupDetailScreen(groupId: id));
      } else {
        await api.care.requestToJoin(g.id);
        if (!mounted) return;
        setState(() => _asked.add(g.id));
        showAgoraSnack(context, 'Request sent. You can open the chat once an admin lets you in.');
      }
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: 'join');
    } finally {
      if (mounted) setState(() => _busy.remove(g.id));
    }
  }

  void _push(Widget w) => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => w));

  @override
  Widget build(BuildContext context) {
    super.build(context);
    if (_all.isEmpty) return const SizedBox.shrink();
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const SectionTitle('Suggested for you'),
      for (final p in _all.people) ActionRow(
        leading: MemberAvatar(userId: p.userId, name: p.name),
        title: Text(p.name),
        subtitle: p.why.isEmpty ? null : Text(p.why, maxLines: 3, overflow: TextOverflow.ellipsis),
        onTap: () => _push(ProfileScreen(userId: p.userId)),
        actions: [
          if (_follows[p.userId] case final bool on) Semantics(
            label: on ? 'Stop following ${p.name}' : 'Follow ${p.name}', button: true, excludeSemantics: true,
            onTap: _busy.contains(p.userId) ? null : () => _follow(p),
            child: OutlinedButton(key: Key('follow-${p.userId}'),
              onPressed: _busy.contains(p.userId) ? null : () => _follow(p), child: Text(on ? 'Following' : 'Follow'))),
        ]),
      for (final g in _all.groups) ActionRow(
        title: Text(g.name),
        subtitle: const Text('Group'),
        actions: [Semantics(label: 'Join ${g.name}', button: true, excludeSemantics: true,
          onTap: _busy.contains(g.id) || _asked.contains(g.id) ? null : () => _join(g),
          child: OutlinedButton(key: Key('join-${g.id}'),
            onPressed: _busy.contains(g.id) || _asked.contains(g.id) ? null : () => _join(g),
            child: Text(_asked.contains(g.id) ? 'Asked' : 'Join')))]),
      const SizedBox(height: 8),
    ]);
  }
}
