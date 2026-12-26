import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/screens/notifications.dart';
import 'package:zulip/agora/screens/onboarding.dart';
import 'package:zulip/agora/services.dart';
import 'package:zulip/agora/theme.dart';

import 'everything.dart';
import 'fake_http.dart';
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
