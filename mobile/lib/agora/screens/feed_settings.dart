import 'package:material_ui/material_ui.dart';

import '../api/feed_models.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';

/// Settings > Home feed: which list Home opens on, what For you may use, and whether it may suggest the member's posts.
class FeedSettingsScreen extends StatelessWidget {
  const FeedSettingsScreen({super.key});

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Home feed')),
    body: AgoraLoader<FeedPrefs>(
      load: AgoraScope.of(context).agora.feed.preferences,
      builder: (context, p, _) => _FeedSettings(initial: p)));
}

class _FeedSettings extends StatefulWidget {
  const _FeedSettings({required this.initial});

  final FeedPrefs initial;

  @override
  State<_FeedSettings> createState() => _FeedSettingsState();
}

class _FeedSettingsState extends State<_FeedSettings> {
  late FeedPrefs _p = widget.initial;
  bool _busy = false;

  @override
  void didUpdateWidget(_FeedSettings old) {
    super.didUpdateWidget(old);
    if (!identical(old.initial, widget.initial)) _p = widget.initial;
  }

  /// The control shows the new value once the server has it.
  Future<void> _set(String key, Object value) async {
    setState(() => _busy = true);
    try {
      final now = await AgoraScope.of(context).agora.feed.setPreference(key, value);
      if (mounted) setState(() => _p = now);
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: 'save');
    }
    if (mounted) setState(() => _busy = false);
  }

  Future<void> _forget() async {
    final feed = AgoraScope.of(context).agora.feed;
    late FeedPrefs now;
    final done = await confirmAndRun(context,
      title: 'Forget everything For you learned from your feedback, likes and saves?', action: 'Forget them',
      danger: true, run: () async {
        await feed.forgetSignals();
        now = await feed.preferences();
      });
    if (!done || !mounted) return;
    setState(() => _p = now);
    showAgoraSnack(context, 'Forgotten.');
  }

  @override
  Widget build(BuildContext context) {
    Widget item(String key, bool on, String title, String help, {bool locked = false}) => SwitchListTile(
      key: Key('feed-$key'), value: on, title: Text(title), subtitle: Text(help),
      onChanged: _busy || locked ? null : (v) => _set(key, v));
    return ListView(padding: const EdgeInsets.only(bottom: 32), children: [
      const SectionTitle('Home opens on'),
      RadioGroup<String>(groupValue: _p.homeDefault,
        onChanged: (v) { if (v != null && !_busy) _set('home_default', v); },
        child: const Column(children: [
          RadioListTile(value: 'following', title: Text('Following'),
            subtitle: Text('Newest first, from people you follow. Nothing is ranked.')),
          RadioListTile(value: 'for_you', title: Text('For you'),
            subtitle: Text('Posts picked for you. Following stays one tap away.')),
        ])),
      const SectionTitle('For you'),
      if (_p.personal) ...[
        item('personalize', _p.personalize, 'Use my research profile to rank For you',
          'Off: For you only uses who you follow, your connections and groups, and how recent a post is.'),
        item('learn_from_activity', _p.learnFromActivity, 'Learn from my likes and saves',
          'Off unless you switch it on. Switching it off again forgets what was learned.'),
      ],
      item('recommendable', _p.recommendable, "Let For you suggest my public posts to people who don't follow me",
        _p.recommendableLocked ? 'This is always off for your account.'
          : 'Off: only your followers see your posts in their feeds. Followers-only posts are never suggested either way.',
        locked: _p.recommendableLocked),
      if (_p.personal) ActionRow(title: Text('Notes For you keeps from your feedback: ${_p.learned}'), actions: [
        TextButton(key: const Key('feed-forget'), onPressed: _busy || _p.learned == 0 ? null : _forget,
          child: const Text('Forget them'))]),
    ]);
  }
}
