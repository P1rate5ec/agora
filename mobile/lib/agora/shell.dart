import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'app_links.dart' show PendingLinks;
import 'chat/chats_tab.dart';
import 'chat/open_chat.dart' show ChatOpenedObserver;
import 'links.dart';
import 'api/agora_models.dart' show TermsState;
import 'push/push.dart';
import 'screens/discover.dart';
import 'screens/home_feed.dart';
import 'screens/notifications.dart';
import 'screens/profile.dart';
import 'screens/questions.dart';
import 'screens/group_links.dart' show JoinByLinkScreen;
import 'screens/groups.dart';
import 'screens/requests.dart';
import 'screens/search.dart';
import 'screens/settings.dart';
import 'screens/support.dart' show agoraWebUrl;
import 'services.dart';
import 'features/features_hub.dart';
import 'features/launch_features.dart';
import 'widgets/agora_glyph.dart';
import 'widgets/loader.dart' show showAgoraSnack;
import 'widgets/parts.dart';
import 'widgets/terms_notice.dart';

export 'push/push.dart' show AgoraTab;

/// Bottom-navigation shell: Agora tabs (Home, Discover, Questions, Chats, Notifications,
/// Profile) next to Zulip's chat UI. Questions is launch core: never gated by launch features.
///
/// [chats] is Zulip's own app (`ZulipApp`), hosted in the Chats tab without its own bottom bar (chat/chat_host.dart),
/// once the member's chat account is on the phone (chat/chats_tab.dart; never
/// the engine's own log-in); tests pass a placeholder. Tabs are kept alive in
/// an IndexedStack so the Zulip event queue and navigation state survive tab switches.
class AgoraShell extends StatefulWidget {
  const AgoraShell({super.key, required this.chats, this.initialTab = AgoraTab.home, this.onFinishProfile,
    this.terms = const TermsState(), this.webBase = agoraWebUrl});

  final Widget chats;
  final AgoraTab initialTab;

  /// Set when the member put off their profile steps: a reminder shows above Agora's tabs, and this opens them.
  final VoidCallback? onFinishProfile;

  /// What the member has accepted; a new version is asked about above Agora's tabs (widgets/terms_notice.dart).
  final TermsState terms;
  final String webBase;

  @override
  State<AgoraShell> createState() => _AgoraShellState();
}

class _AgoraShellState extends State<AgoraShell> with WidgetsBindingObserver {
  late AgoraTab _tab = widget.initialTab;
  ValueNotifier<PushTap?>? _taps;
  PendingLinks? _links;
  bool _built = false;

  /// The profile reminder was dismissed; it comes back with the next start of the app.
  bool _reminderHidden = false;

  /// The Alerts tab was opened since the start of the app.
  bool _alertsShown = false;

  /// The Terms notice was answered ("I accept" or "Not now").
  bool _termsHidden = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final taps = AgoraScope.of(context).push.lastTap;
    if (!identical(taps, _taps)) {
      _taps?.removeListener(_onTap);
      _taps = taps..addListener(_onTap);
      if (taps.value != null) _onTap();
    }
    final links = AgoraScope.of(context).links;
    if (!identical(links, _links)) {
      _links?.removeListener(_onLink);
      _links = links..addListener(_onLink);
      links.restored.then((_) => WidgetsBinding.instance.addPostFrameCallback((_) => _onLink()));
    }
  }

  @override
  void dispose() {
    _taps?.removeListener(_onTap);
    _links?.removeListener(_onLink);
    ChatOpenedObserver.opened.removeListener(_onChatOpened);
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  /// A tapped push (or in-app link): leaves whatever is open, shows the tab for its kind, then opens the thing
  /// itself. A push says only what kind it is and which item; the item says what it is about.
  Future<void> _onTap() async {
    final t = _taps?.value;
    if (t == null) return;
    final s = AgoraScope.of(context);
    // At the first build (a push that launched the app) nothing is open above the shell yet.
    if (_built) Navigator.of(context).popUntil((r) => r.isFirst);
    setState(() => _tab = t.tab);
    if (t.conversationId case final String id) {
      await s.chat.openConversation(id, topic: t.topic, messageId: t.messageId);
      return;
    }
    final itemId = t.itemId;
    if (itemId == null) return;
    try {
      final n = await s.agora.markRead(itemId);
      // A newer tap, or signed out meanwhile: this one is over.
      if (n == null || !mounted || !identical(_taps?.value, t)) return;
      await openLink(context, linkFor(n));
    } catch (_) {
      // The tab is already the right one; the item is in Alerts too.
    }
  }

  /// A link to Agora's website opened the app (app_links.dart), now or before the member was in.
  void _onLink() {
    final links = _links;
    if (!mounted || links == null) return;
    if (links.invite != null || links.cutShort) {
      links.forgetInvite();
      showAgoraSnack(context, 'You are already a member, so this invite is not used up. You can pass it on.');
    }
    if (links.takeGroup() case final String link) {
      final nav = Navigator.of(context)..popUntil((r) => r.isFirst);
      nav.push(MaterialPageRoute<void>(builder: (_) => JoinByLinkScreen(link: link)));
    }
  }

  /// The chat app opened a conversation itself (a tapped chat notification): show it.
  void _onChatOpened() {
    if (!mounted || _tab == AgoraTab.chats) return;
    Navigator.of(context).popUntil((r) => r.isFirst);
    setState(() => _tab = AgoraTab.chats);
  }

  @override
  void initState() {
    super.initState();
    ChatOpenedObserver.opened.addListener(_onChatOpened);
    WidgetsBinding.instance.addObserver(this);
    WidgetsBinding.instance.addPostFrameCallback((_) => _count());
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _count();
  }

  void _count() {
    if (mounted) unawaited(AgoraScope.of(context).unread.refresh());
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

  int _unreadOn(AgoraTab tab) => switch (tab) {
    AgoraTab.chats => AgoraScope.of(context).unread.chats,
    AgoraTab.notifications => AgoraScope.of(context).unread.alerts,
    _ => 0};

  @override
  Widget build(BuildContext context) {
    _built = true;
    _alertsShown |= _tab == AgoraTab.notifications;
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
      body: SafeArea(top: title == null, bottom: false, child: Column(children: [
        // One note at a time, and none in Chats: that is a whole app with its own bar.
        if (title != null && !_termsHidden && TermsNotice.canShow(widget.terms, webBase: widget.webBase))
          // Scrolls when large text makes it tall, and leaves the screen under it some room.
          ConstrainedBox(constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.6),
            child: SingleChildScrollView(child: TermsNotice(terms: widget.terms, webBase: widget.webBase,
              onAccepted: () => setState(() => _termsHidden = true),
              onLater: () => setState(() => _termsHidden = true))))
        else if (widget.onFinishProfile case final go? when title != null && !_reminderHidden)
          _ProfileReminder(onContinue: go, onDismiss: () => setState(() => _reminderHidden = true)),
        Expanded(key: const ValueKey('tabs'), child: IndexedStack(
          index: _tab.index,
          children: [
            const HomeFeedScreen(),
            const _DiscoverTab(),
            const QuestionsScreen(),
            AgoraChatsTab(chats: widget.chats),
            // Loading the list tells the server that the member saw it (then no e-mail about it), so not before it is shown.
            if (_alertsShown) const NotificationsScreen() else const SizedBox.shrink(),
            const ProfileScreen(),
          ])),
      ])),
      // Tab labels stay one line: short words, not scaled with the text size (iOS tab bars behave the
      // same way); the screen itself still follows the member's text size.
      bottomNavigationBar: MediaQuery.withNoTextScaling(child: ListenableBuilder(
        listenable: AgoraScope.of(context).unread, builder: (context, _) => NavigationBar(
        selectedIndex: _tab.index,
        onDestinationSelected: (i) {
          setState(() => _tab = AgoraTab.values[i]);
          _count();
        },
        destinations: [
          for (final (tab, glyph, label) in _destinations)
            NavigationDestination(
              icon: _Counted(_unreadOn(tab), child: AgoraGlyph(glyph, outlined: true)),
              selectedIcon: _Counted(_unreadOn(tab), child: AgoraGlyph(glyph)),
              label: label,
              tooltip: _titles[tab] ?? label),
        ]))));
  }
}

/// A tab's icon with the number that waits behind it.
class _Counted extends StatelessWidget {
  const _Counted(this.count, {required this.child});

  final int count;
  final Widget child;

  @override
  Widget build(BuildContext context) => count < 1 ? child : Badge(
    label: Text(count > 99 ? '99+' : '$count', semanticsLabel: '$count unread'), child: child);
}

/// After "I'll finish this later", in the web's words.
class _ProfileReminder extends StatelessWidget {
  const _ProfileReminder({required this.onContinue, required this.onDismiss});

  final VoidCallback onContinue;
  final VoidCallback onDismiss;

  @override
  Widget build(BuildContext context) => Semantics(container: true, label: 'Finish your profile',
    child: Material(color: Theme.of(context).colorScheme.surfaceContainerHighest,
      child: ActionRow(key: const Key('profile-reminder'),
        title: const Text('Complete your profile to get better matches.'),
        actions: [
          TextButton(onPressed: onContinue, child: const Text('Continue')),
          IconButton(tooltip: 'Dismiss for now', onPressed: onDismiss, icon: const Icon(Icons.close)),
        ])));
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
