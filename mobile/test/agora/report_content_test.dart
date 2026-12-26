import 'dart:convert';
import 'dart:io';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/features/web_tools.dart' show webTools;
import 'package:zulip/agora/widgets/report_content.dart';

import 'fake_http.dart';
import 'screen_helpers.dart';

/// Everything members write for others can be reported from the phone. The list is the server's (the web's
/// `fixtures/reportable.json`, kept current by the services' tests); a new entry fails here until a screen offers
/// [ReportContent], or one of the lists below says what covers it.

/// The feature's own report control: file and the call in it.
const _own = {
  'anomaly:entry': ('features/anomaly/match.dart', 'drawer.report('),
  'business:org': ('social/business_org.dart', 'api.report('),
  'coldread:reading': ('features/cold_read_mine.dart', 'api.reportReading('),
  'coldread:submission': ('features/cold_read_reader.dart', 'api.report('),
  'frontdesk:question': ('features/front_desk_question.dart', 'api.report('),
  'ideamarket:idea': ('money/idea_screen.dart', 'api.report('),
  'lookthenpay:listing': ('money/listing_screen.dart', 'api.report('),
  'profile:profile': ('screens/profile_actions.dart', "kind: 'profile'"),
  'questions:post': ('screens/questions_thread.dart', '_api.reportPost('),
  'questions:question': ('screens/questions_detail.dart', '_api.report('),
  'secondopinion:question': ('features/second_opinion_detail.dart', 'api.report('),
  'surveys:comment': ('social/survey_discussion.dart', 'api.reportComment('),
  'surveys:survey': ('social/survey_take.dart', 'api.report('),
  'tickles:canon': ('social/tickle_detail.dart', "_report(context, 'canon'"),
  'tickles:evidence': ('social/tickle_reality.dart', "api.report('evidence'"),
  'tickles:proposal': ('social/tickle_proposals.dart', "api.report('proposal'"),
  'tickles:tickle': ('social/tickle_detail.dart', "_report(context, 'tickle'"),
};

/// Shown only inside something else that has a control: reported together with it.
const _within = {
  'datafinder:card': 'datafinder:request', 'escrow:dispute': 'escrow:deal', 'escrow:dispute_note': 'escrow:deal',
  'ftlabs:event': 'ftlabs:engagement', 'ftlabs:handover': 'ftlabs:engagement', 'ftlabs:staff_title': 'ftlabs:lab',
  'ftlabs:test_note': 'ftlabs:engagement', 'governance:mediation_note': 'governance:dispute',
  'governance:mediator': 'governance:dispute', 'handover:terms': 'handover:agreement',
  'ideamarket:score': 'ideamarket:idea', 'integrations:work': 'profile:profile',
  'ipregistry:version': 'ipregistry:record', 'ledger:review': 'ledger:contribution',
  'ledger:version': 'ledger:agreement', 'outsideear:adviser': 'outsideear:thanks',
  'overmyshoulder:helper': 'overmyshoulder:request', 'overmyshoulder:rating': 'overmyshoulder:request',
  'profile:pen_name': 'profile:profile', 'requests:answer': 'requests:request', 'requests:rating': 'requests:request',
  'secondopinion:answer': 'secondopinion:question', 'secondopinion:expert': 'secondopinion:question',
  'settleit:claim': 'settleit:record', 'settleit:response': 'settleit:record', 'settleit:result': 'settleit:record',
  'settleit:test': 'settleit:record', 'signedskills:skill': 'signedskills:version',
  'signedskills:withdrawal': 'signedskills:version', 'tickles:branch': 'tickles:proposal',
  'tickles:revision': 'tickles:canon',
};

/// No screen of the phone shows it to anybody but its author; the website's page, where it is shown, reports it.
const _notHere = {'business:interest', 'frontdesk:desk', 'frontdesk:note', 'ftlabs:card', 'ftlabs:source',
  // Not on the website either.
  'bots:skill', 'bots:swap', 'byoagent:agent', 'byoagent:exchange', 'feed:dead_end', 'payments:plan', 'questions:ban',
  'reputation:award', 'surveys:answer'};

void main() {
  final sources = {for (final f in Directory('lib/agora').listSync(recursive: true).whereType<File>())
    if (f.path.endsWith('.dart')) f.path.replaceFirst('lib/agora/', ''): f.readAsStringSync()};
  final used = {for (final text in sources.values)
    for (final m in RegExp(r"(?:ReportContent|ReportPart)\(\s*'(\w+:\w+)'").allMatches(text)) m.group(1)!};
  final surfaces = (jsonDecode(File('../web/src/lib/__tests__/fixtures/reportable.json').readAsStringSync()) as Map)
    .keys.cast<String>().toSet();
  // Missing Piece has phone screens for its core; only its other pages are on the website.
  final onTheWeb = {for (final t in webTools) if (t.module != 'missingpiece') t.module};

  test('everything members write can be reported where the phone shows it', () {
    final missing = <String>[];
    for (final ref in surfaces) {
      if (used.contains(ref) || _notHere.contains(ref) || onTheWeb.contains(ref.split(':').first)) continue;
      if (const {'missingpiece:opportunity', 'missingpiece:challenge', 'missingpiece:result'}.contains(ref)) continue;
      final at = _within[ref] ?? ref;
      final own = _own[at];
      if (own != null ? !(sources[own.$1] ?? '').contains(own.$2) : !used.contains(at)) missing.add(ref);
    }
    check(missing).isEmpty();
  });

  test('nothing is named that the server does not know', () {
    final named = {...used, ..._own.keys, ..._within.keys, ..._within.values, ..._notHere};
    check(named.difference(surfaces)).isEmpty();
  });

  group('the control', () {
    const reports = 'POST /v1/moderation/reports';
    late FakeBackend fake;
    setUp(() => fake = FakeBackend());

    Future<void> show(WidgetTester tester, Widget child, {double textScale = 1}) async {
      usePhone(tester);
      await tester.pumpWidget(screen(fake.services(), Scaffold(body: child), textScale: textScale));
    }

    testWidgets('one thing: two taps, only its id is sent, and it cannot be sent twice', (tester) async {
      final semantics = tester.ensureSemantics();
      fake.on(reports, {'id': 'r1'});
      await show(tester, ReportContent('requests:request', 'q7', 'this note'));
      expect(find.bySemanticsLabel('Report this note'), findsOneWidget);
      await tester.tap(find.text('Report'));
      await tester.pumpAndSettle();
      expect(find.text('Report this note'), findsOneWidget);
      await tester.enterText(find.byType(TextField), ' Look at line 2 ');
      await tapShown(tester, find.byKey(const Key('reason-spam')));
      check(fake.lastBody(reports)).deepEquals({'kind': 'content', 'target_id': 'requests:request:q7',
        'reason': 'spam', 'details': 'Look at line 2'});
      expect(find.text('Reported'), findsOneWidget);
      check(tester.widget<ButtonStyleButton>(find.byKey(const Key('report-requests:request:q7'))).onPressed).isNull();
      semantics.dispose();
    });

    testWidgets('several things: asks which one; what is reported leaves the list', (tester) async {
      fake.on(reports, {'id': 'r1'});
      await show(tester, const ReportContent.any([ReportPart('escrow:deal', 'd1', 'this deal'),
        ReportPart('escrow:milestone', 'm1', 'the milestone'), ReportPart('escrow:milestone', 'm2', 'my own', mine: true)]));
      await tester.tap(find.text('Report'));
      await tester.pumpAndSettle();
      expect(find.text('My own'), findsNothing);
      await tester.tap(find.text('The milestone'));
      await tester.pumpAndSettle();
      await tapShown(tester, find.byKey(const Key('reason-spam')));
      check(fake.lastBody(reports)['target_id']).equals('escrow:milestone:m1');
      await tapShown(tester, find.text('Report'));
      expect(find.text('Report this deal'), findsOneWidget);
    });

    testWidgets('nothing for my own words or without an id', (tester) async {
      await show(tester, Column(children: [ReportContent('assists:assist', 'a1', 'this', mine: true),
        ReportContent('assists:assist', null, 'this')]));
      expect(find.byType(TextButton), findsNothing);
    });

    testWidgets('a failure says so, keeps what was typed, and can be tried again', (tester) async {
      fake.on(reports, http.Response('{"detail":"x"}', 500));
      await show(tester, ReportContent('assists:assist', 'a1', 'this thank-you'), textScale: 2);
      await tester.tap(find.text('Report'));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField), 'Not true');
      await tapShown(tester, find.byKey(const Key('reason-spam')));
      expect(find.textContaining('Agora had a problem on its side'), findsOneWidget);
      expect(find.text('Not true'), findsOneWidget);
      fake.on(reports, {'id': 'r1'});
      await tapShown(tester, find.byKey(const Key('reason-spam')));
      expect(find.text('Reported'), findsOneWidget);
    });
  });
}
