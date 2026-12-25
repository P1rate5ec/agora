import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/features/data_finder.dart';
import 'package:zulip/agora/services.dart';

import 'everything.dart';
import 'everything_tools.dart';
import 'fake_http.dart';
import 'screen_helpers.dart';

const _v = '/v1/datafinder';

void main() {
  late FakeBackend fake;
  late AgoraServices s;

  Future<void> open(WidgetTester tester, Widget w) async {
    usePhone(tester);
    s = fake.services();
    await tester.pumpWidget(screen(s, w));
    await tester.pumpAndSettle();
  }

  setUp(() => fake = everything());

  testWidgets('search, then ask the group without either being named', (tester) async {
    fake
      ..on('POST $_v/search', {'count': 1, 'datasets': [datasetJson], 'limited': true})
      ..on('POST $_v/hits/hit1/request', {'id': 'dr9'});
    await open(tester, const DataFinderScreen());
    await tapShown(tester, find.widgetWithText(FilledButton, 'Search'));
    expect(find.text('Describe what you need in a few words.'), findsOneWidget);
    await tester.enterText(find.widgetWithText(TextField, 'What data do you need?'), 'Mouse liver RNA');
    await tester.enterText(find.widgetWithText(TextField, 'Organism or material (optional)'), 'Mouse');
    await tapShown(tester, find.widgetWithText(FilledButton, 'Search'));
    check(fake.lastBody('POST $_v/search')).deepEquals({'text': 'Mouse liver RNA', 'organism': 'Mouse'});
    await tester.scrollUntilVisible(find.text('Ask this group'), 200, scrollable: find.byType(Scrollable).last);
    expect(find.text('Very large dataset · Ask first'), findsOneWidget);
    await tapShown(tester, find.text('Ask this group'));
    await tester.enterText(find.byKey(const Key('write-text')), 'We study livers.');
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_v/hits/hit1/request')).deepEquals({'message': 'We study livers.'});
    expect(find.text('Request sent'), findsOneWidget);
  });

  testWidgets('my requests: withdraw one, open the conversation of another', (tester) async {
    fake.on('POST $_v/requests/dr1/withdraw', {'status': 'withdrawn'});
    await open(tester, const DataFinderScreen(initialTab: DataFinderScreen.requestsTab));
    await tapShown(tester, find.text('Withdraw'));
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    check(count(fake, 'POST $_v/requests/dr1/withdraw')).equals(1);
    await tester.scrollUntilVisible(find.text('Open the conversation'), 200, scrollable: find.byType(Scrollable).last);
    expect(find.text('Held by Soil lab'), findsOneWidget);
    await tapShown(tester, find.text('Open the conversation'));
    check(s.push.lastTap.value!.conversationId).equals('42');
  });

  testWidgets('a group agrees or declines; private chats are not offered as groups', (tester) async {
    fake
      ..on('GET /v1/groups', [groupOf(), {...groupOf(), 'id': 'g8', 'name': 'A data chat', 'kind': 'datafinder_conversation'}])
      ..on('POST $_v/requests/dr3/decide', {'status': 'revealed'});
    await open(tester, const DataFinderScreen(initialTab: DataFinderScreen.groupTab, groupId: 'g8'));
    expect(find.text('A data chat'), findsNothing);
    expect(find.textContaining('From a researcher working in Biology.'), findsOneWidget);
    await tapShown(tester, find.text('Agree to talk'));
    check(count(fake, 'POST $_v/requests/dr3/decide')).equals(0);
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    check(fake.lastBody('POST $_v/requests/dr3/decide')).deepEquals({'reveal': true});
    await tapShown(tester, find.text('Decline'));
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    check(fake.lastBody('POST $_v/requests/dr3/decide')).deepEquals({'reveal': false});
  });
}
