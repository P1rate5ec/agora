import 'dart:convert';
import 'dart:io';

import 'package:checks/checks.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/app.dart';
import 'package:zulip/agora/app_links.dart';
import 'package:zulip/agora/auth/device_wipe.dart';
import 'package:zulip/agora/auth/token_provider.dart';
import 'package:zulip/agora/auth/token_store.dart';

import 'fake_http.dart';

const _web = 'https://app.example';
const _code = 'AGORA-ABCDE-FGHJK-MNPQR-STVWX';
const _token = 'abc123.ZmFrZXNpZ25hdHVyZTEyMzQ1Ng';

/// Signed in or not, without a browser.
class _Tokens extends DevTokenProvider {
  _Tokens({this.signedIn = true}) : super('dev:alice');

  bool signedIn;

  @override
  bool get interactive => true;
  @override
  Future<bool> restore() async => signedIn;
  @override
  Future<String?> accessToken() async => signedIn ? 'dev:alice' : null;
  @override
  Future<void> signIn() async => signedIn = true;
}

/// What the phone does when a link is tapped while the app runs.
Future<void> _tapLink(WidgetTester tester, String url) async {
  await tester.binding.defaultBinaryMessenger.handlePlatformMessage('flutter/navigation',
    const JSONMethodCodec().encodeMethodCall(MethodCall('pushRouteInformation', {'location': url, 'state': null})),
    (_) {});
  await tester.pumpAndSettle();
}

FakeBackend _member() => FakeBackend()
  ..on('GET /v1/account/me', {'user_id': 'u1', 'adult_confirmed': true, 'age_checked': true})
  ..on('GET /v1/profile/onboarding', {'completed': true})
  ..on('GET /v1/feed/home', {'items': <Object>[], 'feed_linked': true})
  ..on('GET /v1/groups/links/$_token', {'status': 'active', 'my_state': 'none',
    'group': {'id': 'g1', 'name': 'Bayes club', 'member_count': 4}});

/// Signed in, but not through the door yet.
FakeBackend _atTheDoor({String check = 'ready'}) => FakeBackend()
  ..on('GET /v1/account/me', {'user_id': 'u1', 'age_checked': false,
    'admission': {'admitted': false, 'state': 'invite_only'}})
  ..on('POST /v1/waitlist/invites/check', {'status': check});

void main() {
  test('only this build\'s website, and only the pages the app has', () {
    AppLinkOpened? read(String url, [String base = _web]) => parseAppLink(Uri.parse(url), base: base);
    for (final url in ['$_web/invite#code=$_code', '$_web/invite/#code=$_code', '$_web/invite?code=$_code',
        '$_web/invite#code=AGORA%2DABCDE%2DFGHJK%2DMNPQR%2DSTVWX']) {
      check(because: url, read(url)).isA<InviteOpened>().has((l) => l.code, 'code').equals(_code);
    }
    check(read('$_web/invite#code=AGORA-ABC')).isA<InviteOpened>().has((l) => l.code, 'code').isNull();
    check(read('$_web/join/$_token')).isA<GroupLinkOpened>().has((l) => l.link, 'link').equals('$_web/join/$_token');
    for (final url in ['$_web/', '$_web/join/', '$_web/joiner/x', '$_web/settings', 'http://app.example/invite',
        'https://app.example.evil.test/invite', 'https://app.example:8443/invite', 'https://evil.test/join/$_token',
        'zulip://login?x=1', '/invite']) {
      check(because: url, read(url)).isNull();
    }
    // A build without a website opens nothing.
    check(read('$_web/invite#code=$_code', '')).isNull();
  });

  test('an invite outlives the app for two days, then not', () async {
    final store = MemoryTokenStore();
    var now = DateTime(2026, 12, 1);
    PendingLinks(store, now: () => now).open(const InviteOpened(_code));
    await Future<void>.delayed(Duration.zero);
    now = now.add(const Duration(days: 1));
    final next = PendingLinks(store, now: () => now);
    await next.restored;
    check(next.invite).equals(_code);
    now = now.add(const Duration(days: 2));
    final late = PendingLinks(store, now: () => now);
    await late.restored;
    check(late.invite).isNull();
    check(store.values).isEmpty();
  });

  testWidgets('a group link that starts the app opens the group\'s card, once', (tester) async {
    tester.platformDispatcher.defaultRouteNameTestValue = '$_web/join/$_token';
    addTearDown(tester.platformDispatcher.clearDefaultRouteNameTestValue);
    final s = _member().services();
    await tester.pumpWidget(AgoraApp(services: s, chats: const Text('chats'), webBase: _web));
    await tester.pumpAndSettle();
    expect(find.text('Bayes club'), findsOneWidget);
    expect(find.byKey(const Key('join-go')), findsOneWidget);
    check(s.links.group).isNull();
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.byType(NavigationBar), findsOneWidget);
  });

  testWidgets('links tapped while the app is open; an invite is not used up by a member', (tester) async {
    final s = _member().services();
    await tester.pumpWidget(AgoraApp(services: s, chats: const Text('chats'), webBase: _web));
    await tester.pumpAndSettle();
    await _tapLink(tester, '$_web/join/$_token');
    expect(find.text('Bayes club'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();
    await _tapLink(tester, '$_web/invite#code=$_code');
    expect(find.textContaining('this invite is not used up'), findsOneWidget);
    check(s.links.invite).isNull();
    check((s.store as MemoryTokenStore).values.keys).not((k) => k.contains(PendingLinks.storeKey));
    // Another page of the website changes nothing, and never becomes a route of ours.
    await _tapLink(tester, '$_web/settings');
    expect(find.byType(NavigationBar), findsOneWidget);
  });

  testWidgets('signed out: the invite waits, and is used at the door after signing in', (tester) async {
    final fake = _atTheDoor()..on('POST /v1/account/confirm-age', {'age_checked': true});
    final store = MemoryTokenStore();
    final s = fake.services(tokenProvider: _Tokens(signedIn: false), store: store);
    await tester.pumpWidget(AgoraApp(services: s, chats: const Text('chats'), webBase: _web));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('link-waiting')), findsNothing);
    await _tapLink(tester, '$_web/invite#code=$_code');
    expect(find.text('Your invite is ready. Sign in or create an account to use it.'), findsOneWidget);
    await tester.tap(find.text('Sign in or create an account'));
    await tester.pumpAndSettle();
    check(fake.lastBody('POST /v1/waitlist/invites/check')).deepEquals({'code': _code});
    expect(find.byKey(const Key('invite-ready')), findsOneWidget);
    // Kept until they are in, so closing the app here loses nothing.
    check(store.values.keys).contains(PendingLinks.storeKey);
    // "Use another code" is not undone by the link.
    await tester.tap(find.text('Use another code'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('invite-code')), findsOneWidget);
  });

  testWidgets('a refused invite says so and is forgotten; a cut-short link too', (tester) async {
    final s = _atTheDoor(check: 'invalid').services();
    await tester.pumpWidget(AgoraApp(services: s, chats: const Text('chats'), webBase: _web));
    await tester.pumpAndSettle();
    await _tapLink(tester, '$_web/invite#code=$_code');
    expect(find.textContaining('This invite does not work.'), findsOneWidget);
    check(s.links.invite).isNull();
    await _tapLink(tester, '$_web/invite#code=AGORA-ABC');
    expect(find.textContaining('does not look like a complete invite code'), findsOneWidget);
  });

  test('sign-out forgets both; a change of member keeps the invite', () async {
    final store = MemoryTokenStore();
    final s = _member().services(store: store);
    s.links..open(const InviteOpened(_code))..open(const GroupLinkOpened('$_web/join/$_token'));
    await store.write(deviceOwnerKey, 'someone else');
    await claimDeviceFor(s, 'u1', keep: {PendingLinks.storeKey});
    check(jsonDecode(store.values[PendingLinks.storeKey]!) as Map).containsKey('code');
    await signOutAndWipe(s);
    check(s.links.invite).isNull();
    check(s.links.group).isNull();
    check(store.values.containsKey(PendingLinks.storeKey)).isFalse();
  });

  // The platform side cannot be built here (no Android SDK, no Xcode); these keep the settings in step.
  group('platform settings', () {
    test('Android: off unless the build has an https website; only the two pages', () {
      final m = File('android/app/src/main/AndroidManifest.xml').readAsStringSync();
      final alias = RegExp(r'<activity-alias[\s\S]*?</activity-alias>').firstMatch(m)![0]!;
      for (final part in ['android:enabled="\${agoraLinksEnabled}"', 'android:targetActivity=".MainActivity"',
          'android:autoVerify="true"', 'android:scheme="https"', 'android:host="\${agoraWebHost}"',
          'android:path="/invite"', 'android:pathPrefix="/join/"', 'flutter_deeplinking_enabled']) {
        check(because: part, alias).contains(part);
      }
      final g = File('android/app/build.gradle.kts').readAsStringSync();
      check(g).contains('manifestPlaceholders["agoraLinksEnabled"]');
      check(g).contains('"links.invalid"');
    });

    test('iOS: the two entitlement files differ only by the website', () {
      final plain = File('ios/Runner/Runner.entitlements').readAsStringSync();
      final links = File('ios/Runner/RunnerLinks.entitlements').readAsStringSync();
      final domains = RegExp(r'\t<key>com\.apple\.developer\.associated-domains</key>\n\t<array>\n'
        r'\t\t<string>applinks:\$\(AGORA_WEB_HOST\)</string>\n\t</array>\n');
      check(domains.hasMatch(links)).isTrue();
      check(links.replaceFirst(domains, '')).equals(plain);
      final config = File('ios/Flutter/Zulip.xcconfig').readAsStringSync();
      check(config).contains('\nAGORA_RUNNER_ENTITLEMENTS=Runner/Runner.entitlements\n');
      check(RegExp(r'^AGORA_WEB_HOST=$', multiLine: true).hasMatch(config)).isTrue();
      final project = File('ios/Runner.xcodeproj/project.pbxproj').readAsStringSync();
      check(project).not((p) => p.contains('CODE_SIGN_ENTITLEMENTS = Runner/Runner.entitlements;'));
      check(RegExp(r'CODE_SIGN_ENTITLEMENTS = "\$\(AGORA_RUNNER_ENTITLEMENTS\)";').allMatches(project)).length.equals(3);
    });
  });
}
