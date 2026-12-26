import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/features/assists_screen.dart';
import 'package:zulip/agora/features/features_hub.dart';
import 'package:zulip/agora/services.dart';

import 'fake_http.dart';

const _text = 'Found the unit error in my flux calculation, which unblocked the whole second chapter.';

Widget _host(AgoraServices s, Widget child) => AgoraScope(services: s, child: MaterialApp(home: child));

Map<String, Object?> _row(String id, {String status = 'pending', bool visible = false, int editsLeft = 5}) => {
  'id': id, 'giver_name': 'Kim', 'receiver_name': 'Lee', 'text': _text, 'context_kind': 'project',
  'status': status, 'visible': visible, 'sha256': 'abc', 'edits_left': editsLeft,
  'created_at': '2026-12-20T10:00:00Z'};

void main() {
  late FakeBackend fake;

  setUp(() => fake = FakeBackend()
    ..on('GET /v1/assists/received', [_row('r1')])
    ..on('GET /v1/assists/given', [_row('g1')])
    ..on('GET /v1/requests/connections', [{'user_id': 'u2', 'display_name': 'Lee'}]));

  Future<void> open(WidgetTester tester, [Widget screen = const AssistsScreen()]) async {
    tester.view.physicalSize = const Size(400, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(_host(fake.services(), screen));
    await tester.pumpAndSettle();
  }

  testWidgets('accept is hidden unless chosen, and carries the text that was read', (tester) async {
    fake.on('POST /v1/assists/r1/respond', _row('r1', status: 'accepted'));
    await open(tester);
    check(find.text(_text).evaluate()).isNotEmpty();
    await tester.tap(find.text('Accept'));
    await tester.pumpAndSettle();
    check(fake.lastBody('POST /v1/assists/r1/respond'))
      .deepEquals({'accept': true, 'visible': false, 'sha256': 'abc'});
  });

  testWidgets('decline asks first; an accepted one can be hidden', (tester) async {
    fake
      ..on('GET /v1/assists/received', [_row('r1'), _row('r2', status: 'accepted', visible: true)])
      ..on('POST /v1/assists/r1/respond', _row('r1', status: 'declined'))
      ..on('POST /v1/assists/r2/visibility', _row('r2', status: 'accepted'));
    await open(tester);
    await tester.tap(find.text('Decline'));
    await tester.pumpAndSettle();
    check(fake.requests.where((r) => r.url.path.endsWith('/respond'))).isEmpty();
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    check(fake.lastBody('POST /v1/assists/r1/respond')).deepEquals({'accept': false});
    await tester.tap(find.byKey(const Key('visible-r2')));
    await tester.pumpAndSettle();
    check(fake.lastBody('POST /v1/assists/r2/visibility')).deepEquals({'visible': false});
  });

  testWidgets('write: pick a connection, live length, send', (tester) async {
    fake.on('POST /v1/assists', _row('new'));
    await open(tester);
    await tester.tap(find.text('Write'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(ActionChip, 'Lee'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('assist-text')), 'Thanks!');
    await tester.pump();
    check(find.text('33 more characters needed').evaluate()).isNotEmpty();
    await tester.tap(find.byKey(const Key('assist-send')));
    await tester.pumpAndSettle();
    check(fake.requests.where((r) => r.method == 'POST')).isEmpty();
    await tester.enterText(find.byKey(const Key('assist-text')), _text);
    await tester.tap(find.byKey(const Key('assist-send')));
    await tester.pumpAndSettle();
    check(fake.lastBody('POST /v1/assists'))
      .deepEquals({'receiver_id': 'u2', 'text': _text, 'context_kind': 'other'});
    check(find.text('To Lee').evaluate()).isNotEmpty(); // now on the Written tab
  });

  testWidgets('written: correct, withdraw, and check the seal', (tester) async {
    fake
      ..on('PATCH /v1/assists/g1', _row('g1'))
      ..on('POST /v1/assists/g1/withdraw', _row('g1', status: 'withdrawn'))
      ..on('GET /v1/assists/g1/verify', {'ok': true, 'sealed_at': '2026-12-20T10:00:00Z'});
    await open(tester);
    await tester.tap(find.text('Written'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Check the seal'));
    await tester.pumpAndSettle();
    check(find.text('Unaltered').evaluate()).isNotEmpty();
    await tester.tap(find.text('Close'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Correct'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('assist-text')), '$_text More.');
    await tester.tap(find.byKey(const Key('assist-send')));
    await tester.pumpAndSettle();
    check(fake.lastBody('PATCH /v1/assists/g1'))
      .deepEquals({'text': '$_text More.', 'context_kind': 'project', 'link': null});
    await tester.tap(find.text('Withdraw'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    check(fake.last('POST /v1/assists/g1/withdraw').method).equals('POST');
  });

  testWidgets('a list that cannot load offers to try again', (tester) async {
    fake.on('GET /v1/assists/received', http.Response('{"detail":"boom"}', 500));
    await open(tester);
    check(find.text('Try again').evaluate()).isNotEmpty();
  });

  testWidgets('profile thank-yous list, with tap targets and labels', (tester) async {
    fake.on('GET /v1/assists/user/u7', {'count': 1, 'recent': [
      {'giver_name': 'A member', 'context_kind': 'other', 'text': _text}]});
    await open(tester, const ShownAssistsScreen(userId: 'u7'));
    check(find.text('From A member').evaluate()).isNotEmpty();
    await open(tester);
    await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
    await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
  });

  testWidgets('the Tools list has an Assists tile only when the server enables it', (tester) async {
    for (final on in [true, false]) {
      fake.on('GET /v1/features', {'modules': {'profile': 'core', if (on) 'assists': 'ga'}});
      final s = fake.services();
      await s.launchFeatures.refresh();
      await tester.pumpWidget(_host(s, FeaturesHub(key: ValueKey(on))));
      await tester.pumpAndSettle();
      check(find.text('Assists').evaluate().length).equals(on ? 1 : 0);
    }
  });
}
