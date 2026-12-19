import 'package:material_ui/material_ui.dart';

import 'chat/chats_tab.dart';
import 'push/push.dart';
import 'screens/discover.dart';
import 'screens/home_feed.dart';
import 'screens/notifications.dart';
import 'screens/profile.dart';
import 'screens/questions.dart';
import 'screens/groups.dart';
import 'screens/requests.dart';
import 'screens/search.dart';
import 'screens/settings.dart';
import 'services.dart';
import 'features/features_hub.dart';
import 'features/launch_features.dart';
import 'widgets/agora_glyph.dart';

export 'push/push.dart' show AgoraTab;

/// Bottom-navigation shell: Agora tabs (Home, Discover, Questions, Chats, Notifications,
/// Profile) next to Zulip's chat UI. Questions is launch core: never gated by launch features.
///
/// [chats] is Zulip's own app (`ZulipApp`), hosted unmodified in the Chats tab
/// once the member's chat account is on the phone (chat/chats_tab.dart; never
/// the engine's own log-in); tests pass a placeholder. Tabs are kept alive in
/// an IndexedStack so the Zulip event queue and navigation state survive tab switches.
class AgoraShell extends StatefulWidget {
  const AgoraShell({super.key, required this.chats, this.initialTab = AgoraTab.home});

  final Widget chats;
  final AgoraTab initialTab;

  @override
  State<AgoraShell> createState() => _AgoraShellState();
}

class _AgoraShellState extends State<AgoraShell> {
  late AgoraTab _tab = widget.initialTab;
  ValueNotifier<PushTap?>? _taps;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final taps = AgoraScope.of(context).push.lastTap;
    if (!identical(taps, _taps)) {
      _taps?.removeListener(_onTap);
      _taps = taps..addListener(_onTap);
      if (taps.value != null) _onTap();
    }
  }

  @override
  void dispose() {
    _taps?.removeListener(_onTap);
    super.dispose();
  }

  /// A tapped push notification switches to the tab for its kind.
  void _onTap() {
    final t = _taps?.value;
    if (t == null) return;
    setState(() => _tab = t.tab);
  }

  void _push(Widget screen) =>
    Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => screen));

  static const _titles = {
    AgoraTab.home: 'Home',
    AgoraTab.discover: 'Discover',
    AgoraTab.questions: 'Questions',
    AgoraTab.notifications: 'Notifications',
    AgoraTab.profile: 'Profile',
  };

  /// Bottom tabs in [AgoraTab] order: tab, icon (glyphs.json) and its one-word label.
  static const _destinations = [
    (AgoraTab.home, 'voice', 'Home'),
    (AgoraTab.discover, 'seek', 'Discover'),
    (AgoraTab.questions, 'question', 'Questions'),
    (AgoraTab.chats, 'talk', 'Chats'),
    (AgoraTab.notifications, 'bell', 'Alerts'),
    (AgoraTab.profile, 'person', 'Profile'),
  ];

  @override
  Widget build(BuildContext context) {
    final title = _titles[_tab];
    return Scaffold(
      // Chats brings its own app bar (Zulip's).
      appBar: title == null ? null : AppBar(title: Text(title), actions: [
        IconButton(tooltip: 'Search', icon: const AgoraGlyph('search'),
          onPressed: () => _push(const SearchScreen())),
        IconButton(tooltip: 'Groups', icon: const AgoraGlyph('group'),
          onPressed: () => _push(const GroupsScreen())),
        // Non-core tools are hidden at launch; shown once the server enables one (GET /v1/features).
        ListenableBuilder(listenable: AgoraScope.of(context).launchFeatures,
          builder: (context, _) => AgoraScope.of(context).launchFeatures.anyOn(Feature.tools)
            ? IconButton(tooltip: 'Tools', icon: const AgoraGlyph('tool'),
                onPressed: () => _push(const FeaturesHub()))
            : const SizedBox.shrink()),
        IconButton(tooltip: 'Settings', icon: const AgoraGlyph('setup'),
          onPressed: () => _push(const SettingsScreen())),
      ]),
      body: SafeArea(top: title == null, bottom: false, child: IndexedStack(
        index: _tab.index,
        children: [
          const HomeFeedScreen(),
          const _DiscoverTab(),
          const QuestionsScreen(),
          AgoraChatsTab(chats: widget.chats),
          const NotificationsScreen(),
          const ProfileScreen(),
        ])),
      // Tab labels stay one line: short words, not scaled with the text size (iOS tab bars behave the
      // same way); the screen itself still follows the member's text size.
      bottomNavigationBar: MediaQuery.withNoTextScaling(child: NavigationBar(
        selectedIndex: _tab.index,
        onDestinationSelected: (i) => setState(() => _tab = AgoraTab.values[i]),
        destinations: [
          for (final (tab, glyph, label) in _destinations)
            NavigationDestination(
              icon: AgoraGlyph(glyph, outlined: true),
              selectedIcon: AgoraGlyph(glyph),
              label: label,
              tooltip: _titles[tab] ?? label),
        ])));
  }
}

/// Discover = suggestions + requests (spec: "Discover (matches, requests)").
class _DiscoverTab extends StatelessWidget {
  const _DiscoverTab();

  @override
  Widget build(BuildContext context) => const DefaultTabController(
    length: 2,
    child: Column(children: [
      TabBar(tabs: [Tab(text: 'Suggestions'), Tab(text: 'Requests')]),
      Expanded(child: TabBarView(
        physics: NeverScrollableScrollPhysics(), // horizontal swipes belong to the cards
        children: [DiscoverScreen(), RequestsScreen()])),
    ]));
}
