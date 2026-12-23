import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/feed_models.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/post_list.dart';
import '../widgets/suggested_for_you.dart';
import 'compose_post.dart';
import 'feed_settings.dart';

const _tabs = {'following': 'Following', 'for_you': 'For you', 'saved': 'Saved'};

/// Home feed, only through Agora's API (`/v1/feed`, the same as the web), so the member's blocks, mutes and muted
/// words apply on the phone too (audit N18): Following (newest first), For you and the member's saved posts.
class HomeFeedScreen extends StatefulWidget {
  const HomeFeedScreen({super.key});

  @override
  State<HomeFeedScreen> createState() => _HomeFeedScreenState();
}

class _HomeFeedScreenState extends State<HomeFeedScreen> {
  final _list = GlobalKey<PostListState>();
  String _tab = 'following';
  bool _picked = false;
  bool _started = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_started) return;
    _started = true;
    // Opens on For you only for members who chose that; Following shows meanwhile, and if this cannot be read.
    AgoraScope.of(context).agora.feed.preferences().then((p) {
      if (mounted && !_picked && p.homeDefault == 'for_you') _show('for_you');
    }, onError: (Object _) {});
  }

  void _show(String tab) {
    if (tab == _tab) return;
    setState(() => _tab = tab);
    // The list below is the same widget with another source.
    WidgetsBinding.instance.addPostFrameCallback((_) => _list.currentState?.restart());
  }

  Future<void> _compose() async {
    final sent = await writePost(context);
    if (sent == null || !mounted) return;
    if (_tab == 'saved') _show('following');
    if (sent.post case final post?) _list.currentState?.addFresh(post);
    await _list.currentState?.reload();
  }

  Future<void> _connect() async {
    final api = AgoraScope.of(context).agora;
    try {
      final url = await api.startFeedLink();
      final ok = await launchUrl(url, mode: LaunchMode.externalApplication);
      if (!ok && mounted) showAgoraSnack(context, 'Could not open $url');
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: 'connect your feed');
    }
  }

  Widget _notLinked(Future<void> Function() reload) => Center(child: SingleChildScrollView(
    padding: const EdgeInsets.all(24), child: Column(mainAxisSize: MainAxisSize.min, children: [
      const Text('Connect your feed to see posts from people you follow.', textAlign: TextAlign.center),
      const SizedBox(height: 12),
      FilledButton(onPressed: _connect, child: const Text('Connect feed')),
      TextButton(onPressed: reload, child: const Text('I have connected it')),
    ])));

  /// What For you goes by, when the server ranks it for this member.
  Widget? _note(FeedTimeline first) {
    if (_tab != 'for_you' || !first.explained || !first.feedLinked) return null;
    final text = first.coldStart ? 'For you gets better once your profile says what you work on. Add your research '
        'interests in Profile.'
      : first.personalized ? 'Picked for you from your research profile and your network.'
      : 'Personalisation is off, so For you shows recent posts from your network and Agora.';
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      HelpText(text, padding: const EdgeInsets.fromLTRB(16, 4, 16, 0)),
      Padding(padding: const EdgeInsets.only(left: 4), child: TextButton(
        onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const FeedSettingsScreen())),
        child: const Text('Feed settings'))),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    final feed = AgoraScope.of(context).agora.feed;
    return Scaffold(
      floatingActionButton: FloatingActionButton(
        tooltip: 'New post', onPressed: _compose, child: const Icon(Icons.edit)),
      body: PostList(key: _list,
        load: (c) => switch (_tab) {
          'for_you' => feed.forYou(maxId: c),
          'saved' => feed.saved(maxId: c),
          _ => feed.home(maxId: c),
        },
        notLinked: _notLinked,
        note: _note,
        aside: _tab == 'saved' ? null : const SuggestedForYou(),
        empty: (_) => switch (_tab) {
          'for_you' => 'Nothing picked for you yet. For you picks posts that fit your research profile and your '
            'network. Say what you work on and it fills up.',
          'saved' => 'No saved posts yet. Tap Save on any post to keep it here. Only you see what you save, and '
            'authors are not told.',
          _ => 'Your feed is empty. Follow people you match with to fill it.',
        },
        header: [
          SingleChildScrollView(scrollDirection: Axis.horizontal, padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
            child: Row(children: [for (final e in _tabs.entries) Padding(padding: const EdgeInsets.only(right: 6),
              child: ChoiceChip(key: Key('feed-tab-${e.key}'), label: Text(e.value), selected: _tab == e.key,
                onSelected: (_) { _picked = true; _show(e.key); }))])),
        ]));
  }
}
