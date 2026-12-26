import 'package:checks/checks.dart';
import 'package:clock/clock.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/auth/token_store.dart';
import 'package:zulip/agora/features/cold_read.dart';
import 'package:zulip/agora/features/cold_read_api.dart';
import 'package:zulip/agora/features/cold_read_mine.dart';
import 'package:zulip/agora/features/cold_read_reader.dart';

import 'everything.dart';
import 'everything_tools.dart';
import 'fake_http.dart';
import 'screen_helpers.dart';

const _v = '/v1/coldread';

void main() {
  late FakeBackend fake;

  Future<void> open(WidgetTester tester, Widget w, {TokenStore? store}) async {
    usePhone(tester);
    await tester.pumpWidget(const SizedBox());
    await tester.pumpWidget(screen(fake.services(store: store), w));
    await tester.pumpAndSettle();
  }

  /// Over another screen, as in the app: it closes itself when it is done.
  Future<void> openReader(WidgetTester tester, Widget w, {TokenStore? store}) async {
    await open(tester, Scaffold(key: UniqueKey(), body: Builder(builder: (context) => TextButton(child: const Text('go'),
      onPressed: () => Navigator.push(context, MaterialPageRoute<void>(builder: (_) => w))))), store: store);
    await tester.tap(find.text('go'));
    await tester.pumpAndSettle();
  }

  /// The reader on the test's clock.
  Widget reader({int left = 60, DateTime Function()? now}) => ColdReadReader(
    read: ColdReadOpen.fromJson(readJson('a1', left: left)), now: now ?? clock.now, stopwatch: clock.stopwatch);

  setUp(() => fake = everything());

  testWidgets('an invitation opens only after a warning, and agrees to confidentiality', (tester) async {
    fake.on('POST $_v/reads/a1/open', readJson('a1'));
    await open(tester, const ColdReadScreen());
    await tapShown(tester, find.text('Read it now'));
    check(count(fake, 'POST $_v/reads/a1/open')).equals(0);
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    check(fake.lastBody('POST $_v/reads/a1/open')).deepEquals({'ack_confidentiality': true});
    expect(find.text('The abstract text'), findsOneWidget);
  });

  testWidgets('the text goes when the time is up, then four answers are sent', (tester) async {
    fake.on('POST $_v/reads/a1/answer', {'ok': true});
    final store = MemoryTokenStore();
    await openReader(tester, reader(), store: store);
    expect(find.text('60 s'), findsOneWidget);
    await tester.pump(const Duration(seconds: 30));
    expect(find.text('30 s'), findsOneWidget);
    await tester.pump(const Duration(seconds: 31));
    await tester.pump();
    expect(find.text('The abstract text'), findsNothing);
    for (final (q, a) in const [('What is this about?', 'Fungi'), ('What did they find?', 'Rain'),
      ('Why does it matter?', 'Crops'), ('What confused you?', 'no')]) {
      await tester.scrollUntilVisible(find.widgetWithText(TextField, q), 100, scrollable: find.byType(Scrollable).first);
      await tester.enterText(find.widgetWithText(TextField, q), a);
    }
    await tapShown(tester, find.text('Send to the author'));
    check(count(fake, 'POST $_v/reads/a1/answer')).equals(0); // "no" is too short for the server
    await tester.enterText(find.widgetWithText(TextField, 'What confused you?'), 'no idea');
    await tester.pump(const Duration(seconds: 1));
    check(store.values[ColdReadDrafts.key]!).contains('no idea');
    check(store.values[ColdReadDrafts.key]!.contains('abstract text')).isFalse();
    await tapShown(tester, find.text('The author may thank me by name'));
    await tapShown(tester, find.text('Send to the author'));
    check(fake.lastBody('POST $_v/reads/a1/answer')).deepEquals({'about': 'Fungi', 'found': 'Rain', 'matters': 'Crops',
      'confused': 'no idea', 'thanks_ok': true});
    check(store.values.containsKey(ColdReadDrafts.key)).isFalse();
  });

  testWidgets('after a restart the server says how much is left, and written answers are still there', (tester) async {
    final store = MemoryTokenStore();
    await ColdReadDrafts(store).save('a2', {'about': 'Fungi, I think'});
    fake
      ..on('GET $_v/reads/a2', readJson('a2', left: 0))
      ..on('GET $_v/invitations', [
        {'assignment_id': 'a2', 'status': 'opened', 'seconds_left': 0, 'answer_deadline': '2099-01-05T15:00:00Z'}]);
    await open(tester, const ColdReadScreen(), store: store);
    await tapShown(tester, find.text('Answer the four questions'));
    check(count(fake, 'POST $_v/reads/a2/open')).equals(0);
    expect(find.text('Fungi, I think'), findsOneWidget);
    expect(find.byKey(const Key('coldread-timer')), findsNothing);
  });

  testWidgets('away from the app the text is covered, and the clock is set by the server on return', (tester) async {
    fake.on('GET $_v/reads/a1', readJson('a1', left: 12));
    await openReader(tester, reader());
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    await tester.pump();
    expect(find.text('The abstract text'), findsNothing);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pumpAndSettle();
    expect(find.text('The abstract text'), findsOneWidget);
    expect(find.text('12 s'), findsOneWidget);
  });

  testWidgets('setting the clock back gives no more time; time asleep counts', (tester) async {
    var shift = const Duration(hours: -3);
    await openReader(tester, reader(now: () => clock.now().add(shift)));
    shift = const Duration(hours: -4);
    await tester.pump(const Duration(seconds: 61));
    expect(find.byKey(const Key('coldread-timer')), findsNothing);
    shift = Duration.zero;
    await openReader(tester, reader(now: () => clock.now().add(shift)));
    expect(find.byKey(const Key('coldread-timer')), findsOneWidget);
    shift = const Duration(minutes: 2); // the stopwatch stood still
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.byKey(const Key('coldread-timer')), findsNothing);
  });

  testWidgets('leave for good, report, and volunteer', (tester) async {
    fake
      ..on('POST $_v/reads/a1/decline', {'ok': true})
      ..on('POST $_v/reads/a1/report', {'ok': true})
      ..on('POST $_v/volunteer', {'active': false});
    await openReader(tester, reader());
    await tapShown(tester, find.text('Never this author again'));
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    check(fake.lastBody('POST $_v/reads/a1/decline')).deepEquals({'never_again': true});
    await openReader(tester, reader());
    await tapShown(tester, find.text('Report this abstract'));
    await tester.enterText(find.widgetWithText(TextField, 'Details (optional)'), 'An advert');
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_v/reads/a1/report')).deepEquals({'reason': 'spam', 'details': 'An advert'});
    await open(tester, const ColdReadScreen());
    await tester.scrollUntilVisible(find.byKey(const Key('cold-volunteer')), 200, scrollable: find.byType(Scrollable).last);
    await tapShown(tester, find.byKey(const Key('cold-volunteer')));
    check(fake.lastBody('POST $_v/volunteer')).deepEquals({'active': false});
  });

  testWidgets('hand in an abstract; it must be long enough', (tester) async {
    fake.on('POST $_v/submissions', submissionJson());
    await open(tester, const ColdReadScreen(initialTab: 1));
    await tapShown(tester, find.text('Get a cold read'));
    await tester.enterText(find.widgetWithText(TextField, 'Title'), 'Fungi');
    await tester.enterText(find.widgetWithText(TextField, 'Abstract'), 'short');
    await tapShown(tester, find.byKey(const Key('form-send')));
    expect(find.text('The abstract needs 195 more characters.'), findsOneWidget);
    final text = 'f' * 200;
    await tester.enterText(find.widgetWithText(TextField, 'Abstract'), text);
    await tester.pump();
    await tapShown(tester, find.text('Someone from one field'));
    await tester.enterText(find.widgetWithText(TextField, 'Which field?'), 'Ecology');
    await tapShown(tester, find.text('Ask 4 readers'));
    check(fake.lastBody('POST $_v/submissions'))
      .deepEquals({'title': 'Fungi', 'abstract': text, 'target': 'field', 'target_field': 'Ecology'});
    expect(find.byType(SubmissionScreen), findsOneWidget);
  });

  testWidgets('results: readings, AI marked, thanks with a note, stop and delete', (tester) async {
    fake
      ..on('POST $_v/readings/cr1/helpful', {'ok': true})
      ..on('POST $_v/submissions/cs1/close', {'ok': true})
      ..on('DELETE $_v/submissions/cs1', {'deleted': true});
    await open(tester, const SubmissionScreen(submissionId: 'cs1'));
    expect(find.textContaining('1 of 3 readings are in. 1 reader has been asked.'), findsOneWidget);
    await tapShown(tester, find.text('This helped'));
    await tester.enterText(find.byKey(const Key('write-text')), 'Thank you!');
    await tapShown(tester, find.byKey(const Key('form-send')));
    check(fake.lastBody('POST $_v/readings/cr1/helpful')).deepEquals({'helpful': true, 'note': 'Thank you!'});
    await tapShown(tester, find.text('AI, not a person'));
    await tapShown(tester, find.text('Stop asking'));
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    check(count(fake, 'POST $_v/submissions/cs1/close')).equals(1);
    await tapShown(tester, find.text('Delete'));
    await tester.tap(find.byKey(const Key('confirm-run')));
    await tester.pumpAndSettle();
    check(count(fake, 'DELETE $_v/submissions/cs1')).equals(1);
  });
}
