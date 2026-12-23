import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/api/agora_models.dart';
import 'package:zulip/agora/auth/sign_in_screen.dart';
import 'package:zulip/agora/screens/contact_signed_out.dart';
import 'package:zulip/agora/screens/group_limit.dart';
import 'package:zulip/agora/screens/group_manage.dart';

import 'fake_http.dart';
import 'screen_helpers.dart';

Map<String, Object?> _group({int members = 4, int? most = 12}) => {'id': 'g1', 'name': 'Bayes club',
  'member_count': members, 'my_role': 'admin', 'max_members': ?most};

void main() {
  group('signed out: contact support', () {
    const route = 'POST /v1/support/contact';
    Future<void> fill(WidgetTester tester, String email, String subject, String body) async {
      await tester.enterText(find.byKey(const Key('contact-email')), email);
      await tester.enterText(find.byKey(const Key('contact-subject')), subject);
      await tester.enterText(find.byKey(const Key('contact-body')), body);
      await tapShown(tester, find.byKey(const Key('contact-send')));
    }

    testWidgets('from the sign-in screen: checked, sent, thanked, and back', (tester) async {
      usePhone(tester);
      final fake = FakeBackend()..on(route, {'id': 't1', 'status': 'open', 'received': true});
      await tester.pumpWidget(screen(fake.services(), SignInScreen(onSignedIn: () {})));
      await tapShown(tester, find.byKey(const Key('cannot-sign-in')));
      await fill(tester, 'not an address', 'x', 'short');
      expect(find.text('Enter the e-mail address to reply to.'), findsOneWidget);
      expect(find.text('Add a short subject.'), findsOneWidget);
      expect(find.text('Tell us a little more, at least a sentence.'), findsOneWidget);
      check(count(fake, route)).equals(0);
      await fill(tester, ' ada@example.org ', 'Lost phone', 'I lost my phone and cannot sign in.');
      check(fake.lastBody(route)).deepEquals({'email': 'ada@example.org', 'subject': 'Lost phone',
        'body': 'I lost my phone and cannot sign in.', 'category': 'account'});
      expect(find.textContaining('will reply by e-mail'), findsOneWidget);
      await tester.tap(find.byKey(const Key('contact-done')));
      await tester.pumpAndSettle();
      expect(find.byType(SignInScreen), findsOneWidget);
    });

    testWidgets('a refusal says why and keeps the text', (tester) async {
      usePhone(tester);
      final fake = FakeBackend()
        ..routes[route] = (_) => http.Response('{"detail": "Too many messages today. Try again tomorrow."}', 429);
      await tester.pumpWidget(screen(fake.services(), const SignedOutContactScreen()));
      await fill(tester, 'ada@example.org', 'Lost phone', 'I lost my phone and cannot sign in.');
      expect(find.text('Too many messages today. Try again tomorrow.'), findsOneWidget);
      expect(find.text('Lost phone'), findsOneWidget);
      fake.routes[route] = (_) => http.Response('{}', 401);
      await tapShown(tester, find.byKey(const Key('contact-send')));
      expect(find.textContaining('session'), findsNothing);
    });

    testWidgets('both screens fit at twice the text size', (tester) async {
      await checkLargeText(tester, FakeBackend().services(), SignInScreen(onSignedIn: () {}));
      await checkLargeText(tester, FakeBackend().services(), const SignedOutContactScreen());
    });
  });

  group('member limit', () {
    testWidgets('its row opens it; the range is checked first; the new limit is saved', (tester) async {
      usePhone(tester);
      final fake = FakeBackend()
        ..on('GET /v1/groups/g1', _group())
        ..on('GET /v1/groups/g1/join-requests', <Object>[])
        ..on('PATCH /v1/groups/g1', _group(most: 20));
      await tester.pumpWidget(screen(fake.services(), const ManageGroupScreen(groupId: 'g1')));
      await tester.pumpAndSettle();
      expect(find.text('Up to 12 members'), findsOneWidget);
      await tapShown(tester, find.byKey(const Key('manage-limit')));
      Future<void> save(String n) async {
        await tester.enterText(find.byKey(const Key('limit-number')), n);
        await tester.tap(find.byKey(const Key('limit-save')));
        await tester.pumpAndSettle();
      }
      await save('');
      expect(find.text('Enter a number.'), findsOneWidget);
      await save('51');
      expect(find.text('A group can have at most 50 members.'), findsOneWidget);
      await save('3');
      expect(find.text('There are already 4 members. The limit cannot be lower.'), findsOneWidget);
      check(count(fake, 'PATCH /v1/groups/g1')).equals(0);
      await save('20');
      check(fake.lastBody('PATCH /v1/groups/g1')).deepEquals({'max_members': 20});
      expect(find.text('The group now takes up to 20 members.'), findsOneWidget);
      expect(find.byType(GroupLimitScreen), findsNothing);
    });

    testWidgets('someone joined meanwhile: said plainly, nothing lost', (tester) async {
      final fake = FakeBackend()..routes['PATCH /v1/groups/g1'] = (_) => http.Response(
        '{"detail": "max_members is below the current member count or above the hard limit"}', 400);
      await tester.pumpWidget(screen(fake.services(), GroupLimitScreen(group: AgoraGroup.fromJson(_group()))));
      await tester.enterText(find.byKey(const Key('limit-number')), '5');
      await tester.tap(find.byKey(const Key('limit-save')));
      await tester.pumpAndSettle();
      expect(find.textContaining('There are more members now'), findsOneWidget);
      await checkLargeText(tester, fake.services(), GroupLimitScreen(group: AgoraGroup.fromJson(_group())));
    });

    testWidgets('a server that does not say has no such row', (tester) async {
      final fake = FakeBackend()..on('GET /v1/groups/g1', _group(most: null));
      await tester.pumpWidget(screen(fake.services(), const ManageGroupScreen(groupId: 'g1')));
      await tester.pumpAndSettle();
      expect(find.text('Name and description'), findsOneWidget);
      expect(find.text('Member limit'), findsNothing);
    });
  });
}
