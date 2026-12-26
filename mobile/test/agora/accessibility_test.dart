import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/ai/ai_client.dart';
import 'package:zulip/agora/ai/approvals_screen.dart';
import 'package:zulip/agora/ai/bot_screens.dart';
import 'package:zulip/agora/ai/connected_ai_screen.dart';
import 'package:zulip/agora/ai/connected_app_screens.dart';
import 'package:zulip/agora/ai/my_ai_screen.dart';
import 'package:zulip/agora/ai/prescreen_screen.dart';
import 'package:zulip/agora/ai/room_screen.dart';
import 'package:zulip/agora/ai/rooms_screen.dart';
import 'package:zulip/agora/ai/skill_screen.dart';
import 'package:zulip/agora/ai/skills_screen.dart';
import 'package:zulip/agora/api/agora_models.dart';
import 'package:zulip/agora/api/matching.dart';
import 'package:zulip/agora/api/mvp_models.dart' show NotificationPrefs;
import 'package:zulip/agora/api/questions.dart';
import 'package:zulip/agora/auth/sign_in_screen.dart';
import 'package:zulip/agora/features/cold_read.dart';
import 'package:zulip/agora/features/cold_read_api.dart';
import 'package:zulip/agora/features/cold_read_mine.dart';
import 'package:zulip/agora/features/cold_read_reader.dart';
import 'package:zulip/agora/features/data_finder.dart';
import 'package:zulip/agora/features/features_hub.dart';
import 'package:zulip/agora/features/front_desk.dart';
import 'package:zulip/agora/features/front_desk_api.dart';
import 'package:zulip/agora/features/front_desk_question.dart';
import 'package:zulip/agora/features/missing_piece.dart';
import 'package:zulip/agora/features/missing_piece_api.dart';
import 'package:zulip/agora/features/missing_piece_post.dart';
import 'package:zulip/agora/features/missing_piece_request.dart';
import 'package:zulip/agora/features/paper_clubs.dart';
import 'package:zulip/agora/features/paper_room.dart';
import 'package:zulip/agora/features/paper_rooms.dart';
import 'package:zulip/agora/features/paper_rooms_api.dart';
import 'package:zulip/agora/features/second_opinion.dart';
import 'package:zulip/agora/features/second_opinion_api.dart';
import 'package:zulip/agora/features/second_opinion_detail.dart';
import 'package:zulip/agora/features/second_opinion_expert.dart';
import 'package:zulip/agora/features/vault_screen.dart';
import 'package:zulip/agora/money/deal_screen.dart';
import 'package:zulip/agora/money/deals_screen.dart';
import 'package:zulip/agora/money/group_money_screen.dart';
import 'package:zulip/agora/money/idea_form.dart';
import 'package:zulip/agora/money/idea_match_screen.dart';
import 'package:zulip/agora/money/idea_screen.dart';
import 'package:zulip/agora/money/ideamarket_screen.dart';
import 'package:zulip/agora/money/listing_screen.dart';
import 'package:zulip/agora/money/lookthenpay_screen.dart';
import 'package:zulip/agora/money/payments_api.dart' show Wallet;
import 'package:zulip/agora/money/purchase_screen.dart';
import 'package:zulip/agora/money/statement_screen.dart';
import 'package:zulip/agora/money/wallet_screen.dart';
import 'package:zulip/agora/screens/about.dart';
import 'package:zulip/agora/screens/account_paused.dart';
import 'package:zulip/agora/screens/avatar_builder.dart';
import 'package:zulip/agora/screens/compose_post.dart';
import 'package:zulip/agora/screens/contact_signed_out.dart';
import 'package:zulip/agora/screens/discover.dart';
import 'package:zulip/agora/screens/feed_settings.dart';
import 'package:zulip/agora/screens/find_groups.dart';
import 'package:zulip/agora/screens/group_limit.dart';
import 'package:zulip/agora/screens/group_links.dart';
import 'package:zulip/agora/screens/group_manage.dart';
import 'package:zulip/agora/screens/group_members.dart';
import 'package:zulip/agora/screens/group_requests.dart';
import 'package:zulip/agora/screens/group_share.dart';
import 'package:zulip/agora/screens/groups.dart';
import 'package:zulip/agora/screens/home_feed.dart';
import 'package:zulip/agora/screens/match_questions.dart';
import 'package:zulip/agora/screens/notification_settings.dart';
import 'package:zulip/agora/screens/notifications.dart';
import 'package:zulip/agora/screens/onboarding.dart';
import 'package:zulip/agora/screens/policy.dart';
import 'package:zulip/agora/screens/post_thread.dart';
import 'package:zulip/agora/screens/privacy.dart';
import 'package:zulip/agora/screens/profile.dart';
import 'package:zulip/agora/screens/questions.dart';
import 'package:zulip/agora/screens/questions_ask.dart';
import 'package:zulip/agora/screens/questions_community.dart';
import 'package:zulip/agora/screens/questions_community_manage.dart';
import 'package:zulip/agora/screens/questions_community_request.dart';
import 'package:zulip/agora/screens/questions_detail.dart';
import 'package:zulip/agora/screens/requests.dart';
import 'package:zulip/agora/screens/safety.dart';
import 'package:zulip/agora/screens/safety_people.dart';
import 'package:zulip/agora/screens/search.dart';
import 'package:zulip/agora/screens/security.dart';
import 'package:zulip/agora/screens/settings.dart';
import 'package:zulip/agora/screens/support.dart';
import 'package:zulip/agora/securemsg/ui/home.dart';
import 'package:zulip/agora/services.dart';
import 'package:zulip/agora/shell.dart';
import 'package:zulip/agora/theme.dart';
import 'package:zulip/agora/widgets/post_list.dart';

import 'ai/shapes.dart';
import 'everything.dart';
import 'everything_tools.dart';
import 'fake_http.dart';
import 'money/money_fixtures.dart' show wallet;
import 'screen_helpers.dart';

const _web = 'https://app.example';
final _group = AgoraGroup.fromJson(groupOf());
final _community = QuestionCommunity.fromJson(community());

/// Every Agora screen with something on it. A tab is given the Scaffold it has in the app.
final Map<String, Widget Function()> _screens = {
  'sign in': () => SignInScreen(onSignedIn: () {}),
  'contact, signed out': () => const SignedOutContactScreen(),
  'onboarding, age': () => OnboardingFlow(onDone: () {}),
  'onboarding, first step': () => OnboardingFlow(needsAdultConfirm: false, onDone: () {}),
  'account paused': () => AccountPausedScreen(onKept: () {}, onSignOut: () {}, account: AgoraAccount.fromJson(const {
    'user_id': 'u1', 'status': 'deactivated', 'deletion_scheduled_at': '2027-01-18T10:00:00+00:00'})),
  'the tabs': () => AgoraShell(chats: const SizedBox(), onFinishProfile: () {}, webBase: _web),
  'the tabs, new terms': () => const AgoraShell(chats: SizedBox(), webBase: _web,
    terms: TermsState(version: 'v2', needed: true)),
  'home': () => const Scaffold(body: HomeFeedScreen()),
  'post': () => const PostThreadScreen(postId: 's1'),
  'new post': () => const ComposePostScreen(),
  'reply': () => ComposePostScreen(replyTo: somePost()),
  'feed settings': () => const FeedSettingsScreen(),
  'member posts': () => const MemberPostsScreen(userId: 'u2', name: 'Bob Reyes'),
  'discover': () => const Scaffold(body: DiscoverScreen()),
  'match questions': () => MatchQuestionsScreen(answers: MatchAnswers.fromJson(const {'enabled': true,
    'offers': ['MCMC'], 'wants': ['Cryo-EM'], 'importance': {'Cryo-EM': 'high'}, 'distance': 2,
    'levels': {'offers': 'shown', 'wants': 'matching', 'importance': 'matching', 'distance': 'off'}})),
  for (final (i, name) in const ['incoming', 'sent', 'interviews', 'connections'].indexed)
    'requests, $name': () => Scaffold(body: RequestsScreen(initialTab: i)),
  'questions': () => const Scaffold(body: QuestionsScreen()),
  'question': () => const QuestionDetailScreen(questionId: 'q1'),
  'ask': () => const AskQuestionScreen(),
  'request a community': () => const RequestCommunityScreen(),
  'manage community': () => const ManageCommunityScreen(slug: 'soil'),
  'edit community': () => EditCommunityScreen(community: _community),
  'community admin': () => AddCommunityAdminScreen(community: _community),
  'community bans': () => CommunityBansScreen(community: _community),
  'notifications': () => const Scaffold(body: NotificationsScreen()),
  'own profile': () => const Scaffold(body: ProfileScreen()),
  'profile': () => const ProfileScreen(userId: 'u5'),
  'edit profile': () => const EditProfileScreen(profile: AgoraProfile(userId: 'u1', displayName: 'Ada')),
  'avatar': () => const AvatarScreen(),
  'groups': () => const GroupsScreen(),
  'new group': () => const NewGroupScreen(),
  'find groups': () => const FindGroupsScreen(),
  'group': () => const GroupDetailScreen(groupId: 'g1', webBase: _web),
  'manage group': () => const ManageGroupScreen(groupId: 'g1'),
  'group members': () => const GroupMembersScreen(groupId: 'g1', canManage: true),
  'group requests': () => const JoinRequestsScreen(groupId: 'g1'),
  'group links': () => const InviteLinksScreen(groupId: 'g1', webBase: _web),
  'join by link': () => const JoinByLinkScreen(link: '$_web/join/$groupToken'),
  'invite a connection': () => const InviteConnectionScreen(groupId: 'g1'),
  'group bans': () => const GroupBansScreen(groupId: 'g1'),
  'group name': () => EditGroupScreen(group: _group),
  'group visibility': () => GroupVisibilityScreen(group: _group),
  'group limit': () => GroupLimitScreen(group: _group),
  'share an update': () => ShareUpdateScreen(group: _group),
  'group assistant': () => const GroupAssistantScreen(groupId: 'g1', groupName: 'Bayes club'),
  'settings': () => const SettingsScreen(),
  'my AI': () => const MyAiScreen(),
  'my AI, a brief': () => const MyAiScreen(briefId: 'br1'),
  'AI drafts': () => const ApprovalsScreen(),
  'study rooms': () => const RoomsScreen(),
  'study room': () => RoomScreen(roomId: roomId),
  'compare notes': () => const PrescreenScreen(id: 'ps1'),
  'connected AIs': () => const ConnectedAiScreen(),
  'app permissions': () => PermissionsScreen(app: Connection.fromJson((shape('connections') as List).first
    as Map<String, Object?>)),
  'app groups': () => AppGroupsScreen(app: Connection.fromJson((shape('connections') as List).first
    as Map<String, Object?>)),
  'app activity': () => AppActivityScreen(app: Connection.fromJson((shape('connections') as List).first
    as Map<String, Object?>)),
  'signed skills': () => const SignedSkillsScreen(webBase: _web),
  'installed skills': () => const SignedSkillsScreen(initialTab: 1),
  'my skills': () => const SignedSkillsScreen(initialTab: 2, webBase: _web),
  'skill': () => SkillScreen(versionId: skillVersionId),
  'bot': () => BotScreen(groupId: 'g1', botId: botId, admin: true),
  'add a bot': () => const AddBotScreen(groupId: 'g1', installed: {}),
  'privacy': () => const PrivacyScreen(),
  'visibility': () => const VisibilityScreen(),
  'notification settings': () => const NotificationPrefsScreen(),
  'notification kind': () => KindPrefsScreen(kind: 'connect_request', prefs: NotificationPrefs.fromJson(const {
    'kinds': <String, Object?>{}, 'defaults': {'push': true, 'email': false}, 'email_kinds': ['connect_request']})),
  'notification delivery': () => const DeliveryScreen(),
  'security': () => const SecurityScreen(),
  'sessions': () => const SessionsScreen(),
  for (final (i, name) in const ['blocked', 'words', 'reports'].indexed)
    'safety, $name': () => SafetyScreen(initialTab: i),
  'filtered requests': () => const FilteredRequestsScreen(),
  'support': () => const SupportScreen(webBase: _web),
  'contact support': () => const NewTicketScreen(),
  'support ticket': () => const TicketScreen(ticketId: 't1'),
  'search': () => const SearchScreen(),
  'rules': () => const ModerationPolicyScreen(),
  'about': () => const AboutAgoraScreen(),
  'tools': () => const FeaturesHub(),
  'over my shoulder': () => const OverMyShoulderScreen(),
  for (final (i, name) in const ['mine', 'for me', 'expert'].indexed)
    'second opinion, $name': () => SecondOpinionScreen(initialTab: i),
  'ask for an opinion': () => const AskOpinionScreen(),
  'an answered opinion': () => const OpinionScreen(opinionId: 'o1'),
  'an opinion to take': () => const OpinionScreen(opinionId: 'o2'),
  'an opinion taken': () => const OpinionScreen(opinionId: 'o3'),
  'an opinion nobody took': () => const OpinionScreen(opinionId: 'o4'),
  'answer an opinion': () => AnswerOpinionScreen(opinion: Opinion.fromJson(opinionJson('o3', 'helper', 'claimed', []))),
  'expert form': () => ExpertFormScreen(expert: ExpertProfile.fromJson(expertJson)),
  for (final (i, name) in const ['inbox', 'mine', 'board', 'teams', 'settings'].indexed)
    'missing piece, $name': () => MissingPieceScreen(initialTab: i),
  'post a missing piece': () => const PostPieceScreen(),
  'a request to answer': () => const PieceRequestScreen(requestId: 'm1'),
  'a request offered on': () => const PieceRequestScreen(requestId: 'm2'),
  'my request': () => const PieceRequestScreen(requestId: 'm3'),
  'close a request': () => ClosePieceScreen(request: PieceRequest.fromJson(myPieceJson('m3')),
    helpers: [for (final h in helpersJson) PieceHelper.fromJson(h)]),
  'cold read': () => const ColdReadScreen(),
  'cold read, mine': () => const ColdReadScreen(initialTab: 1),
  'cold read, reading': () => ColdReadReader(read: ColdReadOpen.fromJson(readJson('a2'))),
  'cold read, questions': () => ColdReadReader(read: ColdReadOpen.fromJson(readJson('a2', left: 0))),
  'hand in an abstract': () => const SubmitAbstractScreen(),
  'my abstract': () => const SubmissionScreen(submissionId: 'cs1'),
  'front desk': () => const FrontDeskScreen(),
  'front desk, asked': () => const FrontDeskScreen(initialTab: FrontDeskScreen.askedTab),
  'open a desk': () => const OpenDeskScreen(),
  'a desk': () => const DeskScreen(deskId: 'd1'),
  'a desk, its settings': () => const DeskScreen(deskId: 'd1', initialTab: 1),
  'a desk question': () => const DeskQuestionScreen(deskId: 'd1', questionId: 'fq1'),
  'answer at a desk': () => AnswerDeskScreen(desk: Desk.fromJson(deskJson('d1')),
    question: DeskQuestion.fromJson(deskQuestionJson('fq1', 'escalated'))),
  'keep a note': () => KeepNoteScreen(desk: Desk.fromJson(deskJson('d1')),
    question: DeskQuestion.fromJson(deskQuestionJson('fq3', 'resolved'))),
  for (final (i, name) in const ['mine', 'open', 'clubs'].indexed)
    'paper rooms, $name': () => PaperRoomsScreen(initialTab: i),
  'open a paper room': () => const OpenRoomScreen(),
  'a paper room': () => const PaperRoomScreen(roomId: 'pr1'),
  'a paper room, outside': () => const PaperRoomScreen(roomId: 'pr2'),
  'a journal club': () => const ClubScreen(clubId: 'pc1'),
  'suggest a paper': () => const SuggestPaperScreen(clubId: 'pc1'),
  'set a meeting': () => MeetingFormScreen(club: PaperClub.fromJson(clubJson())),
  for (final (i, name) in const ['search', 'mine', 'groups'].indexed)
    'data finder, $name': () => DataFinderScreen(initialTab: i),
  'vault': () => const VaultScreen(),
  'secure messages, not set up': () => const SecureMessagesScreen(),
  'secure messages, about': () => const AboutSecureMessages(),
  'wallet': () => const WalletScreen(),
  'statement': () => StatementScreen(name: 'My wallet', wallet: Wallet(wallet())),
  'group money': () => const GroupMoneyScreen(groupId: 'g1'),
  'deals': () => const DealsScreen(),
  for (final id in const ['d1', 'review', 'deliver', 'dispute', 'decide']) 'deal $id': () => DealScreen(dealId: id),
  'look then pay': () => const LookThenPayScreen(),
  for (final id in const ['l1', 'l2']) 'listing $id': () => ListingScreen(listingId: id),
  for (final id in const ['b1', 'b2']) 'purchase $id': () => PurchaseScreen(purchaseId: id),
  'idea market': () => const IdeaMarketScreen(),
  for (final id in const ['i1', 'i2']) 'idea $id': () => IdeaScreen(ideaId: id),
  for (final id in const ['k1', 'k2']) 'match $id': () => IdeaMatchScreen(matchId: id),
  'post an idea': () => const IdeaFormScreen(),
};

/// Dialogs and sheets: the screen they are on and what opens them.
final Map<String, (Widget Function(), Finder)> _dialogs = {
  'report a member': (() => Scaffold(body: Builder(builder: (context) => TextButton(child: const Text('open'),
    onPressed: () => showDialog<Object>(context: context, builder: (_) => const ReportDialog())))), find.text('open')),
  'connect': (() => const Scaffold(body: DiscoverScreen()), find.byKey(const Key('discover-connect'))),
  'delete the picture': (() => const AvatarScreen(), find.byKey(const Key('photo-delete'))),
  'archive a group': (() => const ManageGroupScreen(groupId: 'g1'), find.byKey(const Key('manage-archive'))),
  'repost': (() => const Scaffold(body: HomeFeedScreen()), find.byTooltip('Repost')),
};

void main() {
  /// Narrow as a small phone and tall enough that everything on the screen is there to be measured.
  Future<void> show(WidgetTester tester, AgoraServices s, Widget child, Brightness b, {double textScale = 1}) async {
    tester.view.physicalSize = const Size(360, 5000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await s.launchFeatures.refresh();
    await tester.pumpWidget(AgoraScope(services: s, child: MaterialApp(debugShowCheckedModeBanner: false,
      theme: AgoraBrand.theme(b), home: child, builder: (context, w) => MediaQuery(
        data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(textScale)), child: w!))));
    await tester.pumpAndSettle();
  }

  Future<void> meets(WidgetTester tester) async {
    await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
    await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
    await expectLater(tester, meetsGuideline(textContrastGuideline));
  }

  for (final b in Brightness.values) {
    for (final MapEntry(key: name, value: build) in _screens.entries) {
      testWidgets('${b.name}: $name', (tester) async {
        final semantics = tester.ensureSemantics();
        final fake = everything();
        await show(tester, fake.services(tokenProvider: BrowserTokens()), build(), b);
        // It was the screen that was measured, not its error state.
        expect(find.text('Try again'), findsNothing);
        await meets(tester);
        semantics.dispose();
      });
    }

    if (b == Brightness.dark) {
      for (final MapEntry(key: name, value: build) in _screens.entries) {
        // Overflow fails the test by itself.
        testWidgets('twice the text size: $name', (tester) async =>
          show(tester, everything().services(tokenProvider: BrowserTokens()), build(), b, textScale: 2));
      }
    }

    for (final MapEntry(key: name, value: (build, opener)) in _dialogs.entries) {
      testWidgets('${b.name}, dialog: $name', (tester) async {
        final semantics = tester.ensureSemantics();
        await show(tester, everything().services(), build(), b);
        await tester.tap(opener);
        await tester.pumpAndSettle();
        expect(find.byType(AlertDialog), findsOneWidget);
        await meets(tester);
        semantics.dispose();
      });
    }

    testWidgets('${b.name}: what an error looks like', (tester) async {
      final semantics = tester.ensureSemantics();
      await show(tester, FakeBackend().services(), const Scaffold(body: NotificationsScreen()), b);
      check(find.text('Try again').evaluate()).isNotEmpty();
      await meets(tester);
      semantics.dispose();
    });
  }

  testWidgets('a screen reader can open the date of birth, and is told what it is', (tester) async {
    final semantics = tester.ensureSemantics();
    await show(tester, everything().services(), OnboardingFlow(onDone: () {}), Brightness.dark);
    tester.semantics.tap(find.semantics.byLabel('Date of birth, not set'));
    await tester.pumpAndSettle();
    expect(find.byType(DatePickerDialog), findsOneWidget);
    semantics.dispose();
  });
}
