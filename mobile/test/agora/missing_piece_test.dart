import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/features/missing_piece.dart';
import 'package:zulip/agora/features/missing_piece_request.dart';

import 'everything.dart';
import 'everything_tools.dart';
import 'fake_http.dart';
import 'screen_helpers.dart';

const _v = '/v1/missingpiece';

void main() {
  late FakeBackend fake;

  Future<void> open(WidgetTester tester, Widget w) async {
    usePhone(tester);
    await tester.pumpWidget(const SizedBox());
    await tester.pumpWidget(screen(fake.services(), w));
    await tester.pumpAndSettle();
  }

  setUp(() => fake = everything());

  testWidgets('the inbox: offer help with a note, or say no', (tester) async {
    var status = 'pinged';
    fake
      ..routes['GET $_v/inbox'] = ((_) => [pieceJson('m1', more: {'my_status': status})])
      ..routes['POST $_v/requests/m1/respond'] = ((_) { status = 'helping'; return {'status': 'helping'}; });
    await open(tester, const MissingPieceScreen());
    expect(find.text('Why you: You list NMR'), findsOneWidget);
    expect(find.text('pinged'), findsNothing);
    await tapShown(tester, find.text('I can help'));
    await tester.enterText(find.byKey(const Key('write-text')), 'I have the machine');
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_v/requests/m1/respond')).deepEquals({'response': 'help', 'note': 'I have the machine'});
    expect(find.text('You offered to help'), findsOneWidget);
    status = 'pinged';
    await open(tester, const MissingPieceScreen(key: Key('again')));
    await tapShown(tester, find.text('Not for me'));
    check(fake.lastBody('POST $_v/requests/m1/respond')).deepEquals({'response': 'decline', 'note': ''});
  });

  testWidgets('a failed offer keeps the words and says why', (tester) async {
    fake.routes['POST $_v/requests/m1/respond'] = (_) =>
      http.Response('{"detail":"this request is closed"}', 409, headers: {'content-type': 'application/json'});
    await open(tester, const PieceRequestScreen(requestId: 'm1'));
    await tapShown(tester, find.text('I can help'));
    await tester.enterText(find.byKey(const Key('write-text')), 'My idea');
    await tapShown(tester, find.byKey(const Key('form-send')));
    expect(find.text('This request is closed.'), findsOneWidget);
    expect(find.text('My idea'), findsOneWidget);
    await tester.tap(find.byType(BackButton));
    await tester.pumpAndSettle();
    expect(find.text('Leave without sending?'), findsOneWidget);
  });

  testWidgets('suggest one of my connections', (tester) async {
    fake.on('POST $_v/requests/m1/refer', {'status': 'pinged'});
    await open(tester, const PieceRequestScreen(requestId: 'm1'));
    await tapShown(tester, find.text('Suggest someone'));
    await tester.tap(find.text('Dana Kim'));
    await tester.pumpAndSettle();
    check(fake.lastBody('POST $_v/requests/m1/refer')).deepEquals({'user_id': 'u5'});
    expect(find.text('We asked Dana Kim.'), findsOneWidget);
  });

  testWidgets('post: says what is missing, then sends everything and shows the request', (tester) async {
    fake.on('POST $_v/requests', myPieceJson('m3'));
    await open(tester, const MissingPieceScreen(initialTab: 1));
    await tester.tap(find.text('Ask'));
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(find.byKey(const Key('form-send')), 300, scrollable: find.byType(Scrollable).first);
    await tapShown(tester, find.byKey(const Key('form-send')));
    expect(find.text('Say in one line what is missing.'), findsOneWidget);
    await tester.drag(find.byType(ListView).first, const Offset(0, 3000));
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'What is missing?'), 'Our model diverges');
    await tester.enterText(find.widgetWithText(TextField, 'Skills that would help'), 'Julia, SDEs, Julia');
    await tapShown(tester, find.text('Those people and the open board'));
    await tapShown(tester, find.text('Help in return'));
    expect(find.text('Payment'), findsNothing); // not available on this server
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_v/requests')).deepEquals({'title': 'Our model diverges', 'description': '',
      'skills': ['Julia', 'SDEs'], 'field': '', 'offers': ['skill_swap'], 'visibility': 'board', 'group_id': null});
    expect(find.byType(PieceRequestScreen), findsOneWidget);
  });

  testWidgets('the author connects with a helper, adds them to a group, and closes with who helped', (tester) async {
    fake
      ..on('GET $_v/requests/m3/helpers/u5/connect', {'message': 'Thanks for offering!'})
      ..on('POST $_v/requests/m3/helpers/u5/connect', {'connect_request_id': 'r9'})
      ..on('POST $_v/requests/m3/helpers/u5/invite', {'status': 'member'})
      ..on('POST $_v/requests/m3/close', myPieceJson('m3', more: {'status': 'resolved'}));
    await open(tester, const PieceRequestScreen(requestId: 'm3'));
    expect(find.text('5 asked · 2 offered to help · 1 said no'), findsOneWidget);
    await tapShown(tester, find.text('Connect'));
    expect(find.text('Thanks for offering!'), findsOneWidget);
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_v/requests/m3/helpers/u5/connect')).deepEquals({'note': 'Thanks for offering!'});
    await tapShown(tester, find.text('Invite to a group').first);
    await tester.tap(find.text('Bayes club'));
    await tester.pumpAndSettle();
    check(fake.lastBody('POST $_v/requests/m3/helpers/u5/invite')).deepEquals({'group_id': 'g1'});
    await tapShown(tester, find.text('Close this request'));
    await tapShown(tester, find.text('It helped, partly'));
    await tapShown(tester, find.text('Nobody here').hitTestable());
    await tester.tap(find.text('Eli Ono').last);
    await tester.pumpAndSettle();
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_v/requests/m3/close')).deepEquals({'helper_id': 'u7', 'outcome': 'partly', 'note': ''});
  });

  testWidgets('taking an offer back asks first', (tester) async {
    fake.on('POST $_v/requests/m2/respond', {'status': 'withdrawn'});
    await open(tester, const PieceRequestScreen(requestId: 'm2'));
    await tapShown(tester, find.text('Take my offer back'));
    check(count(fake, 'POST $_v/requests/m2/respond')).equals(0);
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    check(fake.lastBody('POST $_v/requests/m2/respond')['response']).equals('decline');
  });

  testWidgets('team invites and the ping switch', (tester) async {
    fake
      ..on('POST $_v/team-invites/ti1/answer', {'status': 'accepted'})
      ..on('PUT $_v/settings', {'pings_enabled': false, 'weekly_limit': 3, 'asked_this_week': 1});
    await open(tester, const MissingPieceScreen(initialTab: MissingPieceScreen.teamsTab));
    await tapShown(tester, find.text('Join the team'));
    check(fake.lastBody('POST $_v/team-invites/ti1/answer')).deepEquals({'accept': true});
    fake.on('POST $_v/team-asks/ta1/answer', {'status': 'interested'});
    await tapShown(tester, find.text("I'm interested"));
    check(fake.lastBody('POST $_v/team-asks/ta1/answer')).deepEquals({'interested': true});
    await tester.scrollUntilVisible(find.textContaining('1 person said yes'), 200, scrollable: find.byType(Scrollable).last);
    await tester.tap(find.text('Settings'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('piece-pings')));
    await tester.pumpAndSettle();
    check(fake.lastBody('PUT $_v/settings')).deepEquals({'pings_enabled': false});
  });

  testWidgets('a long inbox loads page by page; a closed request says so', (tester) async {
    fake.routes['GET $_v/inbox'] = (r) => switch (r.url.queryParameters['offset']) {
      '0' => [for (var i = 0; i < 20; i++) pieceJson('p$i', more: {'title': 'Piece $i'})],
      _ => [pieceJson('p19', more: {'title': 'Piece 19'}), pieceJson('p20', more: {'title': 'Piece 20'})]};
    await open(tester, const MissingPieceScreen());
    await tester.scrollUntilVisible(find.text('Show more'), 600, scrollable: find.byType(Scrollable).last);
    await tapShown(tester, find.text('Show more'));
    check(fake.last('GET $_v/inbox').url.queryParameters).deepEquals({'limit': '20', 'offset': '20'});
    await tester.scrollUntilVisible(find.text('Piece 20'), 300, scrollable: find.byType(Scrollable).last);
    expect(find.text('Show more'), findsNothing);
    await open(tester, const PieceRequestScreen(requestId: 'gone'));
    expect(find.text('This request is closed, or it was never shared with you.'), findsOneWidget);
    expect(find.text('Try again'), findsNothing);
  });
}
