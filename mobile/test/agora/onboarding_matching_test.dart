import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/screens/onboarding.dart';

import 'fake_http.dart';
import 'screen_helpers.dart';

const _answers = '/v1/matching/answers', _recognition = '/v1/matching/recognition';
const _offered = {'enabled': true, 'offers': <String>[], 'wants': <String>[],
  'levels': {'offers': 'matching', 'wants': 'matching'}, 'limits': {'items': 8, 'length': 80}};

/// The optional matching questions among the profile steps, and the co-author switch on the last one.
void main() {
  late FakeBackend fake;
  var done = false;

  setUp(() {
    done = false;
    final state = {'steps': <Object>[], 'completed': false, 'next_step': 'goals'};
    fake = FakeBackend()
      ..on('GET /v1/profile/me', {'user_id': 'u1', 'display_name': 'Ada', 'onboarding': state})
      ..on('PUT /v1/profile/onboarding', state)
      ..on('POST /v1/profile/onboarding/finish', state)
      ..on('GET $_answers', _offered)
      ..on('PUT $_answers', _offered);
  });

  /// Opens at "What you are looking for", the page before the questions, and goes on.
  Future<void> toQuestions(WidgetTester tester, {double textScale = 1}) async {
    usePhone(tester);
    await tester.pumpWidget(screen(fake.services(), OnboardingFlow(needsAdultConfirm: false, onDone: () => done = true),
      textScale: textScale));
    await tester.pumpAndSettle();
    expect(find.text('What you are looking for'), findsOneWidget);
    await tapShown(tester, find.byKey(const Key('onboarding-next')));
  }

  testWidgets('no such part while the questions are off, failing or unknown to the server', (tester) async {
    for (final answer in [{'enabled': false}, http.Response('{"detail":"x"}', 500), http.Response('{}', 404)]) {
      fake.on('GET $_answers', answer);
      await tester.pumpWidget(const SizedBox());
      await toQuestions(tester);
      expect(find.text('Open questions'), findsOneWidget);
      expect(find.byType(SnackBar), findsNothing);
      expect(find.text('Recognised by co-authors'), findsNothing);
    }
  });

  testWidgets('skipped, or passed without an answer: nothing is saved', (tester) async {
    final semantics = tester.ensureSemantics();
    await toQuestions(tester);
    expect(find.text('Better matches (optional)'), findsOneWidget);
    expect(find.bySemanticsLabel('Part 4 of 5'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('mq-wants')), 'beam time');
    await tester.pump();
    await tapShown(tester, find.text('Skip for now'));
    expect(find.text('Open questions'), findsOneWidget);
    await tapShown(tester, find.byKey(const Key('onboarding-next')));
    check(done).isTrue();
    check(count(fake, 'PUT $_answers')).equals(0);
    check([for (final r in fake.requests) if (r.method == 'PUT') r.body]).not((b) => b.any((it) => it.contains('match')));
    await tester.pumpWidget(const SizedBox());
    await toQuestions(tester);
    await tapShown(tester, find.byKey(const Key('onboarding-next')));
    expect(find.text('Open questions'), findsOneWidget);
    check(count(fake, 'PUT $_answers')).equals(0);
    semantics.dispose();
  });

  testWidgets('answers are saved, for matching only unless chosen; a refusal keeps the member and the text here',
      (tester) async {
    await toQuestions(tester);
    fake.on('PUT $_answers', http.Response('{"detail":"this text is not allowed"}', 400));
    await tester.enterText(find.byKey(const Key('mq-offers')), 'mass spectrometry');
    await tapShown(tester, find.byKey(const Key('onboarding-next')));
    expect(find.textContaining('This text is not allowed'), findsOneWidget);
    expect(find.text('mass spectrometry'), findsOneWidget);
    fake.on('PUT $_answers', _offered);
    await tapShown(tester, find.byKey(const Key('onboarding-next')));
    check(fake.lastBody('PUT $_answers')).deepEquals({'offers': ['mass spectrometry'], 'wants': <String>[],
      'levels': {'offers': 'matching', 'wants': 'matching'}});
    expect(find.text('Open questions'), findsOneWidget);
    await tapShown(tester, find.byKey(const Key('onboarding-back')));
    expect(find.text('Better matches (optional)'), findsOneWidget);
  });

  testWidgets('the co-author switch is on the last page when the server offers it', (tester) async {
    fake
      ..on('GET $_answers', {'enabled': false})
      ..on('GET $_recognition', {'enabled': true, 'recognised': true})
      ..on('PUT $_recognition', {'enabled': true, 'recognised': false});
    await toQuestions(tester);
    await tapShown(tester, find.byKey(const Key('privacy-recognition')));
    check(fake.lastBody('PUT $_recognition')).deepEquals({'recognised': false});
    fake.on('GET $_recognition', http.Response('{}', 500));
    await tester.pumpWidget(const SizedBox());
    await toQuestions(tester);
    expect(find.text('Recognised by co-authors'), findsNothing);
    expect(find.text('Try again'), findsNothing);
  });

  testWidgets('fits a small phone at twice the text size', (tester) async {
    fake.on('GET $_recognition', {'enabled': true, 'recognised': true});
    await toQuestions(tester, textScale: 2);
    for (var i = 0; i < 6; i++) {
      await tester.drag(find.byType(Scrollable).first, const Offset(0, -500));
      await tester.pumpAndSettle();
    }
    await tapShown(tester, find.byKey(const Key('onboarding-next')));
    await tester.scrollUntilVisible(find.byKey(const Key('privacy-recognition')), 200,
      scrollable: find.byType(Scrollable).first);
  });
}
