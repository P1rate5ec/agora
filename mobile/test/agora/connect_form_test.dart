import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/screens/connect_dialog.dart';

import 'fake_http.dart';
import 'screen_helpers.dart';

/// A button that opens the form and keeps what came back.
Future<List<ConnectDraft?>> _open(WidgetTester tester, {double textScale = 1}) async {
  usePhone(tester);
  final got = <ConnectDraft?>[];
  await tester.pumpWidget(screen(FakeBackend().services(), Scaffold(body: Builder(builder: (context) => TextButton(
    onPressed: () async => got.add(await showDialog<ConnectDraft>(context: context,
      builder: (_) => const ConnectNoteDialog(name: 'Cal'))),
    child: const Text('open')))), textScale: textScale));
  await tester.tap(find.text('open'));
  await tester.pumpAndSettle();
  return got;
}

void main() {
  testWidgets('three prompts start lines of the note', (tester) async {
    final got = await _open(tester);
    await tapShown(tester, find.text('What caught your eye'));
    await tapShown(tester, find.text('What you hope for'));
    await tapShown(tester, find.byKey(const Key('connect-send')));
    check(got.single!.note).equals('What caught my eye: \nWhat I hope for:');
    check(got.single!.time).isNull();
  });

  testWidgets('one time can be suggested, and taken back', (tester) async {
    final got = await _open(tester);
    Future<void> pick() async {
      await tapShown(tester, find.byKey(const Key('connect-time')));
      // Tomorrow or later, so the time is never in the past.
      await tester.tap(find.byTooltip('Next month'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('15'));
      await tester.tap(find.text('OK'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('OK'));
      await tester.pumpAndSettle();
    }
    await pick();
    expect(find.textContaining('Suggested: '), findsOneWidget);
    await tapShown(tester, find.byKey(const Key('connect-time-clear')));
    expect(find.textContaining('Suggested: '), findsNothing);
    await pick();
    await tapShown(tester, find.byKey(const Key('connect-send')));
    check(got.single!.time!.day).equals(15);
    check(got.single!.time!.hour).equals(12);
  });

  testWidgets('the form fits at twice the text size', (tester) async {
    await _open(tester, textScale: 2);
    expect(find.byKey(const Key('connect-note')), findsOneWidget);
  });

  testWidgets('too soon to ask again says when, without sounding like a failure', (tester) async {
    final fake = FakeBackend()..routes['POST /v1/requests'] =
      (_) => http.Response('{"detail":"You can ask again on 5 January 2027."}', 429);
    final s = fake.services();
    await tester.pumpWidget(screen(s, Scaffold(body: Builder(builder: (context) => TextButton(
      onPressed: () async {
        try {
          await s.agora.sendRequest('u2');
        } catch (e) {
          if (context.mounted) showSendRequestError(context, e);
        }
      },
      child: const Text('send'))))));
    await tester.tap(find.text('send'));
    await tester.pumpAndSettle();
    expect(find.text('Not just yet'), findsOneWidget);
    expect(find.text('You can ask again on 5 January 2027.'), findsOneWidget);
    expect(find.textContaining("Couldn't"), findsNothing);
  });
}
