import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/api/agora_models.dart';
import 'package:zulip/agora/app.dart';
import 'package:zulip/agora/screens/onboarding.dart';

import 'fake_http.dart';
import 'screen_helpers.dart';

const _put = 'PUT /v1/profile/onboarding';
const _finish = 'POST /v1/profile/onboarding/finish';
const _later = 'POST /v1/profile/onboarding/later';

/// Leaving the profile steps: whatever was left blank, the member gets in, and no saved answer is emptied.
void main() {
  late FakeBackend fake;

  /// What the server says about onboarding, before and after.
  Map<String, Object?> state({bool? needs = true, bool completed = false, bool deferred = false, String? next}) => {
    'steps': <Object>[], 'completed': completed, 'needs_onboarding': ?needs, 'deferred': deferred, 'next_step': next};

  void profile([Map<String, Object?> more = const {}, String? next = 'basics']) =>
    fake.on('GET /v1/profile/me', {'user_id': 'u1', 'display_name': 'Ada', ...more, 'onboarding': state(next: next)});

  setUp(() {
    fake = FakeBackend()
      ..on('GET /v1/account/me', {'user_id': 'u1', 'age_checked': true})
      ..on('GET /v1/profile/onboarding', state())
      ..on(_put, state())
      ..on(_finish, state())
      ..on(_later, state())
      ..on('GET /v1/feed/home', {'items': <Object>[], 'feed_linked': true});
    profile();
  });

  Future<void> open(WidgetTester tester) async {
    usePhone(tester);
    await tester.pumpWidget(AgoraApp(services: fake.services(), chats: const Text('CHATS')));
    await tester.pumpAndSettle();
  }

  Future<void> next(WidgetTester tester) => tapShown(tester, find.byKey(const Key('onboarding-next')));

  String box(WidgetTester tester, String key) =>
    tester.widget<TextField>(find.byKey(Key('ob-$key'))).controller!.text;

  void checkInside() {
    expect(find.byType(OnboardingFlow), findsNothing);
    expect(find.text('Discover'), findsOneWidget);
  }

  testWidgets('Finish with everything blank gets in, even while the server still answers completed: false',
      (tester) async {
    await open(tester);
    expect(find.text('About you'), findsOneWidget);
    for (var i = 0; i < 3; i++) {
      await next(tester);
    }
    expect(find.text('Finish'), findsOneWidget);
    check(tester.widget<Text>(find.byKey(const Key('ob-missing'))).data!)
      .equals('Still empty: short bio, fields, career stage, what you are looking for, open questions. '
        'You can finish now and add them any time from Profile.');
    check(count(fake, _finish)).equals(0);
    await next(tester);
    check(count(fake, _finish)).equals(1);
    checkInside();
    // Nothing was typed, so nothing was sent that could empty a saved answer.
    for (final r in fake.requests.where((r) => r.method == 'PUT')) {
      check(r.body).contains('"data":{}');
    }
  });

  testWidgets('an older server without the finish route does not keep the member out', (tester) async {
    fake.routes..remove(_finish)..remove(_later);
    fake.on('GET /v1/profile/onboarding', state(needs: null));
    await open(tester);
    for (var i = 0; i < 4; i++) {
      await next(tester);
    }
    checkInside();
  });

  testWidgets('a Finish that fails says so, stays, and can be tried again', (tester) async {
    fake.on(_finish, http.Response('{"detail":"down"}', 503));
    profile(const {}, 'open');
    await open(tester);
    expect(find.text('Open questions'), findsOneWidget);
    await next(tester);
    expect(find.textContaining("Couldn't save"), findsOneWidget);
    expect(find.byType(OnboardingFlow), findsOneWidget);
    fake.on(_finish, state(needs: false, completed: true));
    await next(tester);
    checkInside();
  });

  testWidgets('every box starts from the saved profile, and only changes are sent', (tester) async {
    profile({'bio': 'Cells', 'fields': ['biology', 'physics'], 'methods': ['MCMC'], 'topics': ['ageing'],
      'career_stage': 'phd', 'goals': ['mentor', 'data sharing'], 'open_questions': ['Why?', 'How?'],
      'availability': 'Fridays'});
    await open(tester);
    check(box(tester, 'display_name')).equals('Ada');
    check(box(tester, 'bio')).equals('Cells');
    await tester.enterText(find.byKey(const Key('ob-bio')), ''); // the member's own blank
    await next(tester);
    check(fake.lastBody(_put)).deepEquals({'step': 'basics', 'data': {'bio': ''}, 'skip': false});
    check(box(tester, 'fields')).equals('biology, physics');
    check(box(tester, 'methods')).equals('MCMC');
    await tester.enterText(find.byKey(const Key('ob-topics')), 'ageing, sleep');
    await tapShown(tester, find.text('Skip for now')); // what was typed is kept all the same
    check(fake.lastBody(_put)).deepEquals({'step': 'research', 'data': {'topics': ['ageing', 'sleep']}, 'skip': true});
    expect(find.text('PhD'), findsOneWidget);
    check(tester.widget<FilterChip>(find.widgetWithText(FilterChip, 'data sharing')).selected).isTrue();
    await tapShown(tester, find.text('mentee'));
    await next(tester);
    check(fake.lastBody(_put)['data']).isA<Map<String, Object?>>().deepEquals({'goals': ['mentor', 'data sharing', 'mentee']});
    check(box(tester, 'open_questions')).equals('Why?\nHow?');
    check(box(tester, 'availability')).equals('Fridays');
    expect(find.textContaining('Still empty: short bio. '), findsOneWidget);
    // Back shows what is there now, and does not send it twice.
    await tapShown(tester, find.text('Back'));
    await tapShown(tester, find.text('Back'));
    check(box(tester, 'topics')).equals('ageing, sleep');
    await next(tester);
    check(fake.lastBody(_put)).deepEquals({'step': 'research', 'data': <String, Object?>{}, 'skip': false});
  });

  testWidgets('an emptied name is not sent and comes back', (tester) async {
    await open(tester);
    await tester.enterText(find.byKey(const Key('ob-display_name')), ' ');
    await next(tester);
    check(fake.lastBody(_put)['data']).isA<Map<String, Object?>>().isEmpty();
    await tapShown(tester, find.text('Back'));
    check(box(tester, 'display_name')).equals('Ada');
  });

  testWidgets("a profile that can't be read shows no empty boxes; retry and later both work", (tester) async {
    fake.on('GET /v1/profile/me', http.Response('{"detail":"x"}', 500));
    await open(tester);
    expect(find.text("Couldn't load your profile"), findsOneWidget);
    expect(find.byType(TextField), findsNothing);
    profile({'bio': 'Cells'});
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    check(box(tester, 'bio')).equals('Cells');
  });

  testWidgets('finish later saves what was typed, gets in, and leaves a reminder that leads back', (tester) async {
    await open(tester);
    await tester.enterText(find.byKey(const Key('ob-bio')), 'Cells');
    fake.on('GET /v1/profile/onboarding', state(needs: false, deferred: true));
    await tapShown(tester, find.text("I'll finish this later"));
    check(fake.lastBody(_put)).deepEquals({'step': 'basics', 'data': {'bio': 'Cells'}, 'skip': false});
    check(count(fake, _later)).equals(1);
    checkInside();
    expect(find.text('Complete your profile to get better matches.'), findsOneWidget);

    profile({'bio': 'Cells'}, 'research');
    await tester.tap(find.text('Continue'));
    await tester.pumpAndSettle();
    expect(find.text('Your research'), findsOneWidget);
    expect(find.textContaining('Welcome back.'), findsOneWidget);
    fake.on('GET /v1/profile/onboarding', state(needs: false, completed: true));
    for (var i = 0; i < 3; i++) {
      await next(tester);
    }
    checkInside();
    expect(find.text('Complete your profile to get better matches.'), findsNothing);
  });

  testWidgets('a member who chose "later" on the web is not asked again; the reminder can be dismissed',
      (tester) async {
    fake.on('GET /v1/profile/onboarding', state(needs: false, deferred: true));
    await open(tester);
    checkInside();
    await tester.tap(find.byTooltip('Dismiss for now'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('profile-reminder')), findsNothing);
  });

  testWidgets('invite-only: the date is asked after the code, and both go in the same call', (tester) async {
    fake
      ..on('GET /v1/account/me', {'user_id': 'u1', 'age_checked': false, 'admission': {'admitted': false,
        'state': 'invite_only'}, 'terms': {'version': 'v1', 'required': false, 'ask': false}})
      ..on('POST /v1/waitlist/invites/check', {'status': 'ready'})
      ..on('POST /v1/account/confirm-age', {'age_checked': true});
    var joined = false;
    await tester.pumpWidget(screen(fake.services(), OnboardingFlow(onDone: () {}, onAgeConfirmed: () => joined = true)));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('birth-date')), findsNothing);
    await tester.enterText(find.byKey(const Key('invite-code')), 'AGORA-ABCDE-FGHJK-MNPQR-STVWX');
    await tester.tap(find.byKey(const Key('use-invite')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('birth-date')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('OK'));
    await tester.pumpAndSettle();
    await next(tester);
    check(fake.lastBody('POST /v1/account/confirm-age').keys).unorderedEquals(['birth_date', 'invite_code']);
    check(joined).isTrue();
  });

  testWidgets('the steps fit a small phone at twice the text size', (tester) async {
    for (final at in ['basics', 'research', 'goals', 'open']) {
      profile(const {}, at);
      await tester.pumpWidget(const SizedBox());
      await checkLargeText(tester, fake.services(), OnboardingFlow(needsAdultConfirm: false, onDone: () {}));
    }
  });

  test('needs_onboarding decides; without it, completed does', () {
    check(OnboardingState.fromJson(state(needs: false)).needsOnboarding).isFalse();
    check(OnboardingState.fromJson(state(needs: null)).needsOnboarding).isTrue();
    check(OnboardingState.fromJson(state(needs: null, completed: true)).needsOnboarding).isFalse();
  });
}
