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

import 'every_screen.dart';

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
    for (final MapEntry(key: name, value: build) in everyScreen.entries) {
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
      for (final MapEntry(key: name, value: build) in everyScreen.entries) {
        // Overflow fails the test by itself.
        testWidgets('twice the text size: $name', (tester) async =>
          show(tester, everything().services(tokenProvider: BrowserTokens()), build(), b, textScale: 2));
      }
    }

    for (final MapEntry(key: name, value: (build, opener)) in everyDialog.entries) {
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
