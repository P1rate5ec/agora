import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/money/idea_form.dart';
import 'package:zulip/agora/money/idea_match_screen.dart';
import 'package:zulip/agora/money/idea_screen.dart';
import 'package:zulip/agora/money/ideamarket_api.dart';
import 'package:zulip/agora/money/ideamarket_screen.dart';

import '../fake_http.dart';
import '../screen_helpers.dart';
import 'money_fixtures.dart';

const _m = '/v1/ideamarket/matches/k1';
const _i = '/v1/ideamarket/ideas/i1';
const _mine = '/v1/ideamarket/ideas/i2';
final _yes = find.byKey(const Key('ask-yes'));

Future<FakeBackend> _open(WidgetTester tester, Widget w, [Map<String, Object?> answers = const {}]) async {
  useTallPhone(tester);
  final fake = moneyServer();
  for (final e in answers.entries) {
    fake.on('GET ${e.key}', e.value);
  }
  await tester.pumpWidget(screen(fake.services(), w));
  await tester.pumpAndSettle();
  return fake;
}

Future<void> _tap(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await tester.tap(f);
  await tester.pumpAndSettle();
}

Future<void> _type(WidgetTester tester, String label, String text) async {
  final f = find.widgetWithText(TextField, label);
  await tester.enterText(f, text);
  await tester.pump();
}

bool _enabled(WidgetTester tester, Finder f) => tester.widget<ButtonStyleButton>(f).onPressed != null;

void main() {
  testWidgets('browse: my fields, order; my scores tell when the teaser changed', (tester) async {
    final fake = await _open(tester, const IdeaMarketScreen());
    expect(find.text('3.7 of 5 (2 scores)'), findsAny);
    await _tap(tester, find.widgetWithText(ChoiceChip, 'In my fields'));
    check(fake.last('GET /v1/ideamarket/ideas').url.queryParameters).deepEquals({'for_me': 'true', 'sort': 'new'});
    await _tap(tester, find.widgetWithText(Tab, 'My scores'));
    expect(find.text('Changed since'), findsOne);
    await _tap(tester, find.widgetWithText(Tab, 'Matches'));
    expect(find.text('Your turn'), findsOne);
  });

  testWidgets('offering to build: words needed, then the match opens', (tester) async {
    final fake = await _open(tester, const IdeaScreen(ideaId: 'i1'), {'/v1/ideamarket/matches': page(const [])});
    fake.on('POST $_i/interest', match({'status': 'proposed'}));
    expect(find.textContaining('Sealed. It is opened to a builder'), findsOne);
    await _tap(tester, find.widgetWithText(FilledButton, 'I can build this'));
    check(_enabled(tester, _yes)).isFalse();
    await _type(tester, 'What you would bring', 'A workshop');
    await _tap(tester, _yes);
    check(fake.lastBody('POST $_i/interest')).deepEquals({'pitch': 'A workshop'});
    expect(find.text('Match'), findsOne);
  });

  testWidgets('scoring: all three numbers, a note, and taking it back', (tester) async {
    final fake = await _open(tester, const IdeaScreen(ideaId: 'i1'));
    fake.routes['POST $_i/scores'] = (_) {
      fake.on('GET $_i', idea({'my_score': {'novelty': 4, 'specificity': 3, 'feasibility': 5, 'current': true}}));
      return <String, Object?>{};
    };
    fake.on('DELETE $_i/scores', <String, Object?>{});
    await _tap(tester, find.text('Score this idea'));
    for (final (aspect, n) in [('Novelty', 4), ('Specificity', 3)]) {
      await _tap(tester, find.bySemanticsLabel('$aspect: $n of 5'));
    }
    check(_enabled(tester, _yes)).isFalse();
    await _tap(tester, find.bySemanticsLabel('Feasibility: 5 of 5'));
    await _tap(tester, _yes);
    check(fake.lastBody('POST $_i/scores')).deepEquals({'novelty': 4, 'specificity': 3, 'feasibility': 5});
    expect(find.text('Your score: novelty 4, specificity 3, feasibility 5.'), findsOne);
    await _tap(tester, find.text('Remove my score'));
    await _tap(tester, _yes);
    check(count(fake, 'DELETE $_i/scores')).equals(1);
  });

  testWidgets('who may not score reads why', (tester) async {
    await _open(tester, const IdeaScreen(ideaId: 'i1'), {_i: idea({'can_score': false,
      'score_block': 'none of its fields is on your profile'})});
    expect(find.text('You cannot score this idea: none of its fields is on your profile.'), findsOne);
    expect(find.text('Score this idea'), findsNothing);
  });

  testWidgets('my idea: invite, compare, withdraw', (tester) async {
    final fake = await _open(tester, const IdeaScreen(ideaId: 'i2'));
    fake.on('GET $_mine/builders', page([{'user_id': 'u2', 'why': 'Builds sensors'}]));
    for (final r in ['invite', 'prior-art', 'withdraw']) {
      fake.on('POST $_mine/$r', <String, Object?>{});
    }
    expect(find.textContaining('Mount a cheap line-scan camera'), findsOne);
    expect(find.text('Have you thought about fouling on the window?'), findsOne);
    check(count(fake, 'GET $_mine/builders')).equals(0);
    await _tap(tester, find.text('Look for people'));
    await _tap(tester, find.text('Invite'));
    check(fake.lastBody('POST $_mine/invite')).deepEquals({'user_id': 'u2'});
    expect(find.text('Invite'), findsNothing);
    await _tap(tester, find.text('Compare again'));
    check(count(fake, 'POST $_mine/prior-art')).equals(1);
    await _tap(tester, find.text('Withdraw'));
    await _tap(tester, _yes);
    check(count(fake, 'POST $_mine/withdraw')).equals(1);
  });

  testWidgets('posting: checks first, warns when the teaser gives the idea away', (tester) async {
    final fake = await _open(tester, const IdeaFormScreen());
    var copied = 'faint parity pattern' as String?;
    fake.routes['POST /v1/ideamarket/leak-check'] = (_) => {'copied': copied};
    fake.on('POST /v1/ideamarket/ideas', idea({'id': 'i7'}));
    final send = find.widgetWithText(FilledButton, 'Seal and keep private');
    await _tap(tester, send);
    expect(find.text('The title needs at least 3 characters.'), findsOne);
    await _type(tester, 'Title', 'Notebooks');
    await _type(tester, 'Teaser (public)', 'A faint parity pattern in notebooks');
    await _type(tester, 'Fields, separated by commas', 'Ecology, Ecology, Physics');
    await _type(tester, 'Full idea (sealed)', 'Print a faint parity pattern in the margin.');
    await _tap(tester, send);
    expect(find.textContaining('“faint parity pattern”'), findsOne);
    check(_enabled(tester, send)).isFalse();
    check(count(fake, 'POST /v1/ideamarket/ideas')).equals(0);
    // Rewording takes the warning away and asks again.
    await _type(tester, 'Teaser (public)', 'Notebooks that repair themselves');
    copied = null;
    await _tap(tester, send);
    final body = fake.lastBody('POST /v1/ideamarket/ideas');
    check(body['fields']).isA<List<Object?>>().deepEquals(['Ecology', 'Physics']);
    check(body.containsKey('confirm_public_overlap')).isFalse();
    check((body['terms'] as Map)['revenue_share_pct']).equals(5);
    check(body.containsKey('publish')).isFalse();
    check(body.containsKey('acknowledge_disclosure')).isFalse();
  });

  testWidgets('posting on the market needs the patent note ticked', (tester) async {
    final fake = await _open(tester, const IdeaFormScreen());
    fake.on('POST /v1/ideamarket/leak-check', {'copied': null});
    fake.on('POST /v1/ideamarket/ideas', idea({'id': 'i7'}));
    await _type(tester, 'Title', 'Notebooks');
    await _type(tester, 'Teaser (public)', 'Notebooks that repair themselves');
    await _type(tester, 'Fields, separated by commas', 'Ecology');
    await _type(tester, 'Full idea (sealed)', 'Print a faint parity pattern in the margin.');
    expect(find.byKey(const Key('publish-understood')), findsNothing);
    await _tap(tester, find.text('Post it on the Idea Market'));
    await _tap(tester, find.widgetWithText(FilledButton, 'Seal and post'));
    expect(find.textContaining('tick the box first'), findsOne);
    check(count(fake, 'POST /v1/ideamarket/ideas')).equals(0);
    await _tap(tester, find.byKey(const Key('publish-understood')));
    await _tap(tester, find.widgetWithText(FilledButton, 'Seal and post'));
    final body = fake.lastBody('POST /v1/ideamarket/ideas');
    check(body['publish']).equals(true);
    check(body['acknowledge_disclosure']).equals(true);
  });

  testWidgets('a private idea goes on the market only after the same note', (tester) async {
    final fake = await _open(tester, const IdeaScreen(ideaId: 'i2'), {_mine: myIdea({'status': 'private'})});
    fake.on('POST $_mine/publish', <String, Object?>{});
    expect(find.text('Withdraw'), findsNothing);
    await _tap(tester, find.text('Post it on the market'));
    check(_enabled(tester, _yes)).isFalse();
    await _tap(tester, find.byKey(const Key('publish-understood')));
    await _tap(tester, _yes);
    check(fake.lastBody('POST $_mine/publish')).deepEquals({'acknowledge_disclosure': true});
  });

  testWidgets('leaving a started form asks first', (tester) async {
    useTallPhone(tester);
    final s = moneyServer().services();
    await tester.pumpWidget(screen(s, const IdeaMarketScreen()));
    await tester.pumpAndSettle();
    await _tap(tester, find.byTooltip('New idea'));
    await _type(tester, 'Title', 'Half an idea');
    await _tap(tester, find.byType(BackButton));
    await _tap(tester, find.text('Stay'));
    expect(find.text('Half an idea'), findsOne);
    await _tap(tester, find.byType(BackButton));
    await _tap(tester, _yes);
    expect(find.text('Idea Market'), findsOne);
    expect(find.text('Half an idea'), findsNothing);
  });

  testWidgets('editing never sends the sealed text as a change', (tester) async {
    final fake = await _open(tester, IdeaFormScreen(was: Idea(myIdea())));
    fake.on('POST /v1/ideamarket/leak-check', {'copied': null});
    fake.on('PATCH $_mine', myIdea());
    expect(find.text('Full idea (sealed)'), findsNothing);
    await _type(tester, 'Title', 'Better title');
    await _tap(tester, find.text('Save changes'));
    check(count(fake, 'PATCH $_mine')).equals(0);
    await _tap(tester, find.byKey(const Key('publish-understood')));
    await _tap(tester, find.text('Save changes'));
    final body = fake.lastBody('PATCH $_mine');
    check(body['acknowledge_disclosure']).equals(true);
    check(body['title']).equals('Better title');
    check(body.containsKey('full_text')).isFalse();
  });

  testWidgets('signing the agreement: the text on the screen, after ticking', (tester) async {
    final fake = await _open(tester, const IdeaMatchScreen(matchId: 'k1'));
    fake.routes['POST $_m/sign'] = (_) {
      fake.on('GET $_m', signedMatch());
      return <String, Object?>{};
    };
    expect(find.text(agreement), findsOne);
    await _tap(tester, find.text('Sign the agreement'));
    check(_enabled(tester, _yes)).isFalse();
    await _tap(tester, find.text('I have read this text and agree to it.'));
    await _tap(tester, _yes);
    check(fake.lastBody('POST $_m/sign')).deepEquals({'agreement_sha256': 'sha-1'});
    expect(find.text('Both of you have signed'), findsOne);
    expect(find.text('2 times, first 20 Dec 2026, 10:00', skipOffstage: false), findsAny);
  });

  testWidgets('a changed agreement cannot be signed; the new text loads', (tester) async {
    final fake = await _open(tester, const IdeaMatchScreen(matchId: 'k1'));
    fake.routes['POST $_m/sign'] = (_) {
      fake.on('GET $_m', match({'agreement': 'A NEW TEXT', 'agreement_sha256': 'sha-2'}));
      return refuse(409, 'The agreement has changed. Read it again.');
    };
    await _tap(tester, find.text('Sign the agreement'));
    await _tap(tester, find.text('I have read this text and agree to it.'));
    await _tap(tester, _yes);
    expect(find.textContaining('The agreement has changed'), findsOne);
    await _tap(tester, find.text('Not now'));
    expect(find.text('A NEW TEXT'), findsOne);
  });

  testWidgets('suggesting terms warns about a signature, and checks what is typed', (tester) async {
    final fake = await _open(tester, const IdeaMatchScreen(matchId: 'k1'));
    fake.on('POST $_m/terms', <String, Object?>{});
    await _tap(tester, find.text('Suggest other terms'));
    expect(find.textContaining('takes that signature back'), findsOne);
    await _type(tester, 'Share of net revenue, in %', '40');
    check(_enabled(tester, _yes)).isFalse();
    expect(find.textContaining('up to 25'), findsOne);
    await _type(tester, 'Share of net revenue, in %', '7.5');
    await _tap(tester, _yes);
    check((fake.lastBody('POST $_m/terms')['terms'] as Map)['revenue_share_pct']).equals(7.5);
  });

  testWidgets('answers by role: accept, decline, answer an invitation, step back', (tester) async {
    Future<FakeBackend> at(String status, String role) async {
      final f = await _open(tester, IdeaMatchScreen(key: ValueKey('$status$role'), matchId: 'k1'),
        {_m: match({'status': status, 'role': role, 'owner_signed': false})});
      for (final r in ['accept', 'decline', 'withdraw']) {
        f.on('POST $_m/$r', <String, Object?>{});
      }
      f.on('POST $_i/interest', match());
      return f;
    }
    var fake = await at('proposed', 'owner');
    await _tap(tester, find.text('Yes, go on to the agreement'));
    check(count(fake, 'POST $_m/accept')).equals(1);
    await _tap(tester, find.text('No, thank you'));
    await _tap(tester, _yes);
    check(count(fake, 'POST $_m/decline')).equals(1);
    fake = await at('invited', 'builder');
    await _tap(tester, find.text('I am interested'));
    await _type(tester, 'What you would bring', 'Time');
    await _tap(tester, _yes);
    check(fake.lastBody('POST $_i/interest')).deepEquals({'pitch': 'Time'});
    fake = await at('accepted', 'builder');
    await _tap(tester, find.text('Step back'));
    await _tap(tester, _yes);
    check(count(fake, 'POST $_m/withdraw')).equals(1);
  });

  testWidgets('after signing: the payment is on the website, the deal opens, notes are compared', (tester) async {
    final fake = await _open(tester, const IdeaMatchScreen(matchId: 'k1'),
      {_m: signedMatch({'deal_id': 'd1', 'deal_state': 'proposed'})});
    fake.on('POST $_m/overlap', <String, Object?>{});
    expect(find.textContaining('You sign and pay for it on the Agora website'), findsOne);
    await _tap(tester, find.text('Compare my earlier notes'));
    await _type(tester, 'Paste your notes', 'My notes of 2024');
    await _tap(tester, _yes);
    check(fake.lastBody('POST $_m/overlap')).deepEquals({'existing_work': 'My notes of 2024'});
    await _tap(tester, find.text('See where it stands'));
    expect(find.text('Deal'), findsOne);
  });
}
