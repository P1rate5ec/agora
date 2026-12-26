import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:zulip/agora/auth/token_store.dart';
import 'package:zulip/agora/crash_report.dart';
import 'package:zulip/agora/widgets/error_reports_tile.dart';

void main() {
  late List<http.Request> sent;
  late CrashReporter reporter;

  setUp(() {
    sent = [];
    reporter = CrashReporter(apiBaseUrl: Uri.parse('https://api.agora.test'), store: MemoryTokenStore(),
      platform: 'ios', release: '1.2.0+5',
      client: MockClient((r) async { sent.add(r); return http.Response('{}', 202); }));
  });

  final stack = StackTrace.fromString(
    '#0 f (package:zulip/agora/screens/discover.dart:41:7)\n#1 g (package:flutter/src/x.dart:1:1)');

  test('sends the kind, a code and the version, never the message or a sign-in', () async {
    await reporter.report('screen', StateError('ada@example.org wrote this'), stack);
    final r = sent.single;
    expect(r.url.toString(), 'https://api.agora.test/v1/support/crash');
    expect(r.headers.containsKey('authorization'), isFalse);
    final body = jsonDecode(r.body) as Map<String, dynamic>;
    expect(body.keys.toSet(), {'route', 'digest', 'platform', 'release'});
    expect(body['route'], '/phone/screen');
    expect(body['digest'], matches(RegExp(r'^StateError-[0-9a-f]+$')));
    expect(r.body, isNot(contains('ada')));
  });

  test('the same error once, a handful in all, and nothing when switched off', () async {
    for (var i = 0; i < 3; i++) {
      await reporter.report('screen', StateError('x'), stack);
    }
    expect(sent, hasLength(1));
    await reporter.setEnabled(false);
    await reporter.report('background', ArgumentError('y'), stack);
    expect(sent, hasLength(1));
    await reporter.setEnabled(true);
    for (var i = 0; i < 9; i++) {
      await reporter.report('screen', StateError('x'), StackTrace.fromString('package:zulip/a.dart:$i:1'));
    }
    expect(sent.length, lessThanOrEqualTo(CrashReporter.maxPerRun));
  });

  testWidgets('the switch turns reports off', (tester) async {
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: ErrorReportsTile(reporter: reporter))));
    await tester.pump();
    await tester.tap(find.byType(SwitchListTile));
    await tester.pump();
    expect(await reporter.enabled, isFalse);
  });
}
