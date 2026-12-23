import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/screens/notifications.dart';

import 'fake_http.dart';
import 'screen_helpers.dart';

const _list = 'GET /v1/notifications';

Map<String, Object?> _row(int i) => {'id': 'n$i', 'kind': 'groups.note', 'title': 'Note $i', 'source': 'agora',
  'read': false, 'created_at': DateTime.utc(2026, 12, 20).subtract(Duration(hours: i)).toIso8601String()};

void main() {
  late FakeBackend fake;

  /// 70 notifications in pages of 30.
  Object? page(http.Request r) {
    final from = int.parse(r.url.queryParameters['before'] ?? '0');
    final to = from + 30 < 70 ? from + 30 : 70;
    return {'items': [for (var i = from; i < to; i++) _row(i)], 'unread_count': 70, 'next_before': to < 70 ? '$to' : null};
  }

  setUp(() => fake = FakeBackend()..routes[_list] = page);

  Widget app() => screen(fake.services(), const Scaffold(body: NotificationsScreen()));

  Future<void> scrollTo(WidgetTester tester, String text) => tester.scrollUntilVisible(find.text(text), 400,
    scrollable: find.byType(Scrollable).first, maxScrolls: 200);

  testWidgets('older notifications load on the way down, each once, to the very last', (tester) async {
    usePhone(tester);
    await tester.pumpWidget(app());
    await tester.pumpAndSettle();
    check(count(fake, _list)).equals(1);
    await scrollTo(tester, 'Note 45');
    await scrollTo(tester, 'Note 69');
    await tester.pumpAndSettle();
    check([for (final r in fake.requests.where((r) => r.url.path == '/v1/notifications'))
      r.url.queryParameters['before']]).deepEquals([null, '30', '60']);
    expect(find.text('Load older notifications'), findsNothing);
  });

  testWidgets('a page that fails keeps the rest and can be tried again', (tester) async {
    usePhone(tester);
    var down = true;
    fake.routes[_list] = (r) => down && r.url.queryParameters['before'] != null
      ? http.Response('{"detail":"x"}', 500) : page(r);
    await tester.pumpWidget(app());
    await tester.pumpAndSettle();
    await scrollTo(tester, "Couldn't load older notifications");
    check(count(fake, _list)).equals(2); // no hammering while it is down
    down = false;
    await tapShown(tester, find.text('Try again'));
    await scrollTo(tester, 'Note 31');
  });

  testWidgets('reading one marks it without losing the place; mark all read marks the rest', (tester) async {
    usePhone(tester);
    fake
      ..routes['POST /v1/notifications/n40/read'] = ((_) => {..._row(40), 'read': true})
      ..on('POST /v1/notifications/read-all', {'marked': 69});
    await tester.pumpWidget(app());
    await tester.pumpAndSettle();
    await scrollTo(tester, 'Note 40');
    await tester.tap(find.text('Note 40'));
    await tester.pumpAndSettle();
    check(tester.widget<Text>(find.text('Note 40')).style).isNull();
    check(tester.widget<Text>(find.text('Note 41')).style).isNotNull();
    // The list did not start over.
    check(fake.requests.where((r) => r.url.path == '/v1/notifications'
      && r.url.queryParameters['before'] == null)).length.equals(1);
    await tester.drag(find.byType(ListView), const Offset(0, 9000));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Mark all read'));
    await tester.pumpAndSettle();
    check(tester.widget<Text>(find.text('Note 1')).style).isNull();
  });

  testWidgets('loading, a failed first page, and nothing new', (tester) async {
    fake.on(_list, http.Response('{"detail":"x"}', 500));
    await tester.pumpWidget(app());
    expect(find.bySemanticsLabel('Loading'), findsOneWidget);
    await tester.pumpAndSettle();
    fake.on(_list, {'items': <Object>[], 'unread_count': 0});
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.text('Nothing new.'), findsOneWidget);
  });

  testWidgets('fits a small phone at twice the text size', (tester) async {
    await checkLargeText(tester, fake.services(), const Scaffold(body: NotificationsScreen()));
  });
}
