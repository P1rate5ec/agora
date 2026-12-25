import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/services.dart';
import 'package:zulip/agora/auth/token_provider.dart';

import 'fake_http.dart';

/// Shared by the launch-core screen tests: one screen under the Agora scope, on a phone-sized view.
Widget screen(AgoraServices s, Widget child, {double textScale = 1}) => AgoraScope(services: s,
  child: MaterialApp(home: child, builder: (context, w) => MediaQuery(
    data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(textScale)), child: w!)));

/// A 360 x 740 phone. Overflow errors fail the test, so pumping a screen here at a large text size checks it fits.
void usePhone(WidgetTester tester) {
  tester.view.physicalSize = const Size(360, 740) * 2;
  tester.view.devicePixelRatio = 2;
  addTearDown(tester.view.reset);
}

/// Pumps [child] at twice the text size and scrolls it to the end.
Future<void> checkLargeText(WidgetTester tester, AgoraServices s, Widget child) async {
  usePhone(tester);
  await tester.pumpWidget(screen(s, child, textScale: 2));
  await tester.pumpAndSettle();
  final list = find.byType(Scrollable);
  if (list.evaluate().isNotEmpty) {
    for (var i = 0; i < 6; i++) {
      await tester.drag(list.first, const Offset(0, -500), warnIfMissed: false);
      await tester.pumpAndSettle();
    }
  }
}

List<String> calls(FakeBackend fake) => [for (final r in fake.requests) '${r.method} ${r.url.path}'];

int count(FakeBackend fake, String call) => calls(fake).where((c) => c == call).length;

/// Scrolls the first list until [finder] can be tapped, then taps it.
Future<void> tapShown(WidgetTester tester, Finder finder) async {
  if (find.byType(SnackBar).evaluate().isNotEmpty) { // It covers the foot of the screen for a moment.
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
  }
  if (finder.evaluate().isEmpty) {
    await tester.scrollUntilVisible(finder, 200, scrollable: find.byType(Scrollable).first);
  }
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

/// A signed-in browser session double: records set-up steps and fresh sign-ins.
class BrowserTokens extends DevTokenProvider {
  BrowserTokens() : super('kc-1');

  final List<String> steps = [];
  int freshSignIns = 0;

  /// What the next browser trip does: finish (default), back out (false) or throw.
  bool finished = true;
  Object? failure;

  @override
  bool get canRunSetUp => true;

  @override
  Future<bool> runSetUp(String kcAction) async {
    steps.add(kcAction);
    if (failure != null) throw failure!;
    return finished;
  }

  @override
  Future<void> signInAgain() async {
    freshSignIns++;
    if (failure != null) throw failure!;
  }
}
