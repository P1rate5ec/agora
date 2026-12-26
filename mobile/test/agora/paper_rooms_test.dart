import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/features/paper_clubs.dart';
import 'package:zulip/agora/features/paper_room.dart';
import 'package:zulip/agora/features/paper_rooms.dart';
import 'package:zulip/agora/features/paper_rooms_api.dart';
import 'package:zulip/agora/services.dart';

import 'everything.dart';
import 'everything_tools.dart';
import 'fake_http.dart';
import 'screen_helpers.dart';

const _v = '/v1/paperrooms';

void main() {
  late FakeBackend fake;
  late AgoraServices s;

  Future<void> open(WidgetTester tester, Widget w) async {
    usePhone(tester);
    s = fake.services();
    await tester.pumpWidget(const SizedBox());
    await tester.pumpWidget(screen(s, w));
    await tester.pumpAndSettle();
  }

  setUp(() => fake = everything());

  testWidgets('a room is found by its paper and opened', (tester) async {
    fake
      ..on('GET $_v/lookup', {'found': true, 'my_room_id': null, 'open_rooms': [doorJson],
        'paper': {'title': 'Rain and fungi', 'authors': ['Doe'], 'year': 2024, 'url': 'https://doi.org/10.1/x'}})
      ..on('POST $_v', roomJson());
    await open(tester, const PaperRoomsScreen());
    expect(find.textContaining('open to connections'), findsOneWidget);
    await tester.tap(find.text('Open a room'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), '10.1/x');
    await tester.pump();
    await tapShown(tester, find.text('Find'));
    check(fake.last('GET $_v/lookup').url.queryParameters).deepEquals({'identifier': '10.1/x'});
    expect(find.text('Deep soil'), findsOneWidget); // someone they know has a room already
    await tapShown(tester, find.text('My connections'));
    await tapShown(tester, find.text('AI summary'));
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_v')).deepEquals({'identifier': '10.1/x', 'audience': 'network', 'ai_summary': false});
    expect(find.byType(PaperRoomScreen), findsOneWidget);
  });

  testWidgets('a paper without a link is typed in', (tester) async {
    fake.on('POST $_v', roomJson());
    await open(tester, const OpenRoomScreen());
    await tester.tap(find.text('The paper has no link'));
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'Title'), 'Old notes');
    await tester.enterText(find.widgetWithText(TextField, 'Authors'), 'Doe, Roe');
    await tester.enterText(find.widgetWithText(TextField, 'Year'), '20');
    await tapShown(tester, find.byKey(const Key('form-send')));
    expect(find.text('Write the year with four digits.'), findsOneWidget);
    await tester.scrollUntilVisible(find.widgetWithText(TextField, 'Year'), -200, scrollable: find.byType(Scrollable).first);
    await tester.enterText(find.widgetWithText(TextField, 'Year'), '1987');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_v')).deepEquals({'details': {'title': 'Old notes', 'authors': ['Doe', 'Roe'],
      'year': 1987, 'abstract': '', 'url': ''}, 'audience': 'mine', 'ai_summary': false}); // typed in: only if asked for
  });

  testWidgets('outside: the door, then joining shows the room', (tester) async {
    fake.routes['POST $_v/pr2/join'] = (_) {
      fake.on('GET $_v/pr2', roomJson(more: {'id': 'pr2', 'is_host': false}));
      return roomJson();
    };
    await open(tester, const PaperRoomScreen(roomId: 'pr2'));
    expect(find.text('Opened this room. 2 people are inside.'), findsOneWidget);
    await tapShown(tester, find.text('Join the room'));
    expect(find.text('Open the chat'), findsOneWidget);
    expect(find.text('Who can join'), findsNothing); // only its host decides that
  });

  testWidgets('inside: the chat, my own summary, who may join, leaving', (tester) async {
    fake
      ..on('PUT $_v/pr1/summary', roomJson())
      ..on('PUT $_v/pr1/summary/hidden', {'hidden': true})
      ..on('PUT $_v/pr1/audience', roomJson())
      ..on('POST $_v/pr1/leave', {'left': true});
    await open(tester, const PaperRoomScreen(roomId: 'pr1'));
    await tapShown(tester, find.text('Open the chat'));
    check(s.push.lastTap.value!.conversationId).equals('42');
    await tapShown(tester, find.text('Hide the AI summary'));
    check(fake.lastBody('PUT $_v/pr1/summary/hidden')).deepEquals({'hidden': true});
    await tapShown(tester, find.text('Write a summary'));
    await tester.enterText(find.byKey(const Key('write-text')), 'Rain helps.');
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('PUT $_v/pr1/summary')).deepEquals({'text': 'Rain helps.'});
    await tapShown(tester, find.text('My connections'));
    check(fake.lastBody('PUT $_v/pr1/audience')).deepEquals({'audience': 'network'});
    await tapShown(tester, find.text('Leave the room'));
    expect(find.text('Someone else becomes the host.'), findsOneWidget);
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    check(count(fake, 'POST $_v/pr1/leave')).equals(1);
  });

  testWidgets('a club: next meeting, votes, suggestions, reminders', (tester) async {
    fake
      ..on('POST $_v/clubs/papers/q1/vote', {'votes': 3})
      ..on('POST $_v/clubs/pc1/papers', {'id': 'q2'})
      ..on('PUT $_v/clubs/pc1/reminders', {'muted': true})
      ..on('POST $_v/clubs/sessions/ms1/cancel', {'cancelled': true});
    await open(tester, const PaperRoomsScreen(initialTab: 2));
    expect(find.textContaining('Next meeting: '), findsOneWidget);
    expect(find.text('Bayes club · Every two weeks'), findsOneWidget);
    await tester.tap(find.text('Friday papers'));
    await tester.pumpAndSettle();
    expect(find.byType(ClubScreen), findsOneWidget);
    expect(find.text('Old bones'), findsOneWidget);
    await tapShown(tester, find.text('Vote · 2'));
    check(count(fake, 'POST $_v/clubs/papers/q1/vote')).equals(1);
    await tapShown(tester, find.text('Suggest a paper'));
    await tester.enterText(find.byType(TextField), 'arXiv:2601.01234');
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_v/clubs/pc1/papers')).deepEquals({'identifier': 'arXiv:2601.01234'});
    await tapShown(tester, find.text('Remind me about meetings'));
    check(fake.lastBody('PUT $_v/clubs/pc1/reminders')).deepEquals({'muted': true});
    await tester.drag(find.byType(ListView).last, const Offset(0, 3000));
    await tester.pumpAndSettle();
    await tapShown(tester, find.text('Cancel it'));
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    check(count(fake, 'POST $_v/clubs/sessions/ms1/cancel')).equals(1);
  });

  testWidgets('a member sees no organiser buttons, an ended club takes no votes', (tester) async {
    fake.on('GET $_v/clubs/pc1', clubJson(more: {'is_organiser': false, 'active': false}));
    await open(tester, const ClubScreen(clubId: 'pc1'));
    expect(find.text('This club has ended.'), findsOneWidget);
    expect(find.text('Set a meeting'), findsNothing);
    expect(find.text('Cancel it'), findsNothing);
    await tapShown(tester, find.text('Vote · 2'));
    check(calls(fake).where((c) => c.endsWith('/vote'))).isEmpty();
  });

  testWidgets('a meeting is set at a suggested time, in UTC', (tester) async {
    fake.on('POST $_v/clubs/pc1/sessions', {'session_id': 'ms2'});
    await open(tester, MeetingFormScreen(club: PaperClub.fromJson(clubJson())));
    await tapShown(tester, find.text('3 of 4, not you'));
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_v/clubs/pc1/sessions')).deepEquals({'start_at': '2099-01-05T15:00:00.000Z'});
  });
}
