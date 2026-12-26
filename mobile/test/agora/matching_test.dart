import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/api/matching.dart';
import 'package:zulip/agora/screens/discover.dart';
import 'package:zulip/agora/screens/match_questions.dart';
import 'package:zulip/agora/screens/privacy.dart';
import 'package:zulip/agora/screens/profile.dart';

import 'fake_http.dart';
import 'screen_helpers.dart';

const _suggestions = 'GET /v1/matching/suggestions';
const _answers = '/v1/matching/answers';
const _recognition = '/v1/matching/recognition';
const _overlap = '/v1/matching/overlap';

Map<String, Object?> _given({List<String> wants = const ['Cryo-EM'], Map<String, String> importance = const {'Cryo-EM': 'high'}}) => {
  'enabled': true, 'offers': ['MCMC'], 'wants': wants, 'importance': importance, 'distance': 3,
  'levels': {'offers': 'shown', 'wants': 'matching', 'importance': 'matching', 'distance': 'off'},
  'limits': {'items': 8, 'length': 80}};

void main() {
  late FakeBackend fake;

  setUp(() => fake = FakeBackend()
    ..on(_suggestions, {'items': [{'user_id': 'u2', 'display_name': 'Bea', 'why': 'Same methods'}]}));

  Future<void> discover(WidgetTester tester) async {
    await tester.pumpWidget(screen(fake.services(), const Scaffold(body: DiscoverScreen())));
    await tester.pumpAndSettle();
  }

  group('Discover', () {
    testWidgets('shows only suggestions while the server offers nothing more', (tester) async {
      fake
        ..on('GET /v1/matching/colleagues', {'items': <Object>[]})
        ..on('GET $_answers', {'enabled': false});
      await discover(tester);
      expect(find.text('Bea'), findsOneWidget);
      expect(find.text('People you already publish with'), findsNothing);
      expect(find.text(matchQuestionsTitle), findsNothing);
      // The same when they fail: no error over the suggestions.
      fake.routes..remove('GET /v1/matching/colleagues')..remove('GET $_answers');
      await tester.pumpWidget(const SizedBox());
      await discover(tester);
      expect(find.text('Bea'), findsOneWidget);
      expect(find.byType(SnackBar), findsNothing);
    });

    testWidgets('a card lists the evidence and the headline', (tester) async {
      fake.on(_suggestions, {'items': [{'user_id': 'u2', 'display_name': 'Bea', 'why': 'Same methods',
        'headline': 'Postdoc, biology', 'evidence': [{'kind': 'offers', 'text': 'They offer Cryo-EM, which you asked for.'}]}]});
      await discover(tester);
      expect(find.text('Postdoc, biology'), findsOneWidget);
      expect(find.text('They offer Cryo-EM, which you asked for.'), findsOneWidget);
    });

    testWidgets('people you already publish with open their profile, also when suggestions ran out', (tester) async {
      fake
        ..on(_suggestions, {'items': <Object>[]})
        ..on('GET /v1/matching/colleagues', {'items': [{'user_id': 'u5', 'display_name': 'Eli', 'headline': 'Physics'}]});
      await discover(tester);
      expect(find.text('People you already publish with'), findsOneWidget);
      await tapShown(tester, find.text('Eli'));
      expect(tester.widget<ProfileScreen>(find.byType(ProfileScreen)).userId, 'u5');
    });

    testWidgets('the questions open from Discover; saving refreshes the suggestions', (tester) async {
      fake
        ..on('GET $_answers', _given())
        ..on('PUT $_answers', _given());
      await discover(tester);
      await tapShown(tester, find.text(matchQuestionsTitle));
      await tapShown(tester, find.byKey(const Key('mq-save')));
      expect(find.byType(MatchQuestionsScreen), findsNothing);
      expect(find.textContaining('Saved. Your suggestions'), findsOneWidget);
      check(count(fake, _suggestions)).equals(2);
    });
  });

  group('matching questions', () {
    Future<void> open(WidgetTester tester, [Map<String, Object?>? given]) async {
      usePhone(tester);
      fake.on('GET $_answers', given ?? _given());
      fake.on('PUT $_answers', given ?? _given());
      await discover(tester);
      await tapShown(tester, find.text(matchQuestionsTitle));
    }

    testWidgets('start from what is saved and send every answer with who it is for', (tester) async {
      await open(tester);
      check(tester.widget<TextField>(find.byKey(const Key('mq-offers'))).controller!.text).equals('MCMC');
      await tester.enterText(find.byKey(const Key('mq-offers')), 'MCMC\n\n  mcmc \nStan   models');
      await tapShown(tester, find.byKey(const Key('mq-offers-level')));
      await tester.tap(find.text('Matching only, never shown').last);
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('mq-wants')));
      await tester.enterText(find.byKey(const Key('mq-wants')), 'cryo-em\nA mentor');
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('mq-matters-a mentor-low')));
      await tester.scrollUntilVisible(find.byKey(const Key('mq-distance')), 200, scrollable: find.byType(Scrollable).first);
      final slider = tester.widget<Slider>(find.byKey(const Key('mq-distance')));
      check(slider.semanticFormatterCallback!(5)).equals('As far from my field as possible');
      slider.onChanged!(5);
      await tester.pumpAndSettle();
      expect(find.text('As far from my field as possible'), findsOneWidget);
      await tapShown(tester, find.byKey(const Key('mq-save')));
      check(fake.lastBody('PUT $_answers')).deepEquals({
        'offers': ['MCMC', 'Stan models'], 'wants': ['cryo-em', 'A mentor'],
        'levels': {'offers': 'matching', 'wants': 'matching', 'importance': 'matching', 'distance': 'off'},
        'importance': {'cryo-em': 'high', 'A mentor': 'low'}, 'distance': 5});
    });

    testWidgets('only the questions the server asks are shown and sent', (tester) async {
      await open(tester, {'enabled': true, 'offers': <String>[], 'wants': ['X'], 'levels': {'offers': 'matching', 'wants': 'matching'}});
      expect(find.text('How much does each one matter?'), findsNothing);
      await tapShown(tester, find.byKey(const Key('mq-save')));
      expect(find.byKey(const Key('mq-distance')), findsNothing);
      check(fake.lastBody('PUT $_answers').keys).unorderedEquals(['offers', 'wants', 'levels']);
    });

    testWidgets('a refusal keeps what was typed; leaving asks first', (tester) async {
      await open(tester);
      fake.on('PUT $_answers', http.Response('{"detail":"this text is not allowed: spam"}', 400));
      await tester.enterText(find.byKey(const Key('mq-offers')), [for (var i = 0; i < 9; i++) 'thing $i'].join('\n'));
      await tester.pumpAndSettle();
      expect(find.text('Only the first 8 are kept.'), findsOneWidget);
      await tapShown(tester, find.byKey(const Key('mq-save')));
      expect(find.text('Could not save your answers. This text is not allowed: spam.'), findsOneWidget);
      await tester.tap(find.byType(BackButton));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Stay'));
      await tester.pumpAndSettle();
      expect(find.byType(MatchQuestionsScreen), findsOneWidget);
      await tester.tap(find.byType(BackButton));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Leave'));
      await tester.pumpAndSettle();
      expect(find.byType(MatchQuestionsScreen), findsNothing);
    });

    testWidgets('fit a small phone at twice the text size', (tester) async {
      await checkLargeText(tester, fake.services(), MatchQuestionsScreen(answers: MatchAnswers.fromJson(_given())));
      fake
        ..on('GET $_answers', _given())
        ..on('GET /v1/matching/colleagues', {'items': [{'user_id': 'u5', 'display_name': 'Eli', 'headline': 'Physics'}]});
      await checkLargeText(tester, fake.services(), const Scaffold(body: DiscoverScreen()));
    });
  });

  group('recognised by co-authors', () {
    Future<void> privacy(WidgetTester tester) async {
      fake.on('GET /v1/account/privacy', {'appear_in_search': true});
      fake.on('GET /v1/reputation/settings', {'rank_visibility': 'public'}); // The rank's part of the page.
      await tester.pumpWidget(screen(fake.services(), const PrivacyScreen()));
      await tester.pumpAndSettle();
    }

    testWidgets('is not shown when the server does not offer it', (tester) async {
      fake.on('GET $_recognition', {'enabled': false});
      await privacy(tester);
      expect(find.text('Recognised by co-authors'), findsNothing);
      fake.routes.remove('GET $_recognition'); // an older server
      await tester.pumpWidget(const SizedBox());
      await privacy(tester);
      expect(find.text('Recognised by co-authors'), findsNothing);
      expect(find.text('Who sees each field'), findsOneWidget);
    });

    testWidgets('can be switched off; a refusal puts the switch back and says so', (tester) async {
      fake
        ..on('GET $_recognition', {'enabled': true, 'recognised': true})
        ..on('PUT $_recognition', {'enabled': true, 'recognised': false});
      await privacy(tester);
      final row = find.byKey(const Key('privacy-recognition'));
      bool on() => tester.widget<SwitchListTile>(row).value;
      check(on()).isTrue();
      await tapShown(tester, row);
      check(fake.lastBody('PUT $_recognition')).deepEquals({'recognised': false});
      check(on()).isFalse();
      expect(find.text('Saved. Suggestions no longer link you to your co-authors.'), findsOneWidget);
      fake.on('PUT $_recognition', http.Response('{"detail":"x"}', 500));
      await tapShown(tester, row);
      check(on()).isFalse();
      expect(find.textContaining('Your earlier choice still applies.'), findsOneWidget);
    });

    testWidgets('what you have in common: its own switch, next to it', (tester) async {
      fake
        ..on('GET $_overlap', {'enabled': true, 'shown': true})
        ..on('PUT $_overlap', {'enabled': true, 'shown': false})
        ..on('GET $_recognition', {'enabled': true, 'recognised': true});
      await privacy(tester);
      final row = find.byKey(const Key('privacy-overlap'));
      check(tester.widget<SwitchListTile>(row).value).isTrue();
      expect(find.textContaining('never words you typed yourself'), findsOneWidget);
      await tapShown(tester, row);
      check(fake.lastBody('PUT $_overlap')).deepEquals({'shown': false});
      check(tester.widget<SwitchListTile>(row).value).isFalse();
      expect(find.text('Saved. Match cards no longer name what you have in common.'), findsOneWidget);
    });

    testWidgets('a failed read has its own retry and leaves the rest usable', (tester) async {
      fake.on('GET $_recognition', http.Response('{"detail":"x"}', 500));
      await privacy(tester);
      expect(find.text('This setting could not be loaded.'), findsOneWidget);
      expect(find.byKey(const Key('privacy-appear_in_search')), findsOneWidget);
      fake.on('GET $_recognition', {'enabled': true, 'recognised': false});
      await tapShown(tester, find.text('Try again'));
      expect(find.byKey(const Key('privacy-recognition')), findsOneWidget);
    });
  });
}
