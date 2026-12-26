import 'dart:convert';
import 'dart:typed_data';

import 'package:checks/checks.dart';
import 'package:cryptography/cryptography.dart' show AesGcm, SecretKey;
import 'package:crypto/crypto.dart' show sha256;
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/money/listing_screen.dart';
import 'package:zulip/agora/money/lookthenpay_open.dart';
import 'package:zulip/agora/money/lookthenpay_screen.dart';
import 'package:zulip/agora/money/prints.dart';
import 'package:zulip/agora/money/purchase_screen.dart';

import '../fake_http.dart';
import '../screen_helpers.dart';
import 'money_fixtures.dart';

const _p = '/v1/lookthenpay/purchases/b1';
const _l = '/v1/lookthenpay/listings/l2';
final _yes = find.byKey(const Key('ask-yes'));

final _key = List<int>.filled(32, 7);
final _keyB64 = base64Encode(_key);
final _plain = Uint8List.fromList(utf8.encode('site,count\nS1,12\n'));
final _plainSha = '${sha256.convert(_plain)}';

/// The package as the seller's browser makes it: 12-byte nonce, then the encrypted bytes and their tag.
Future<Uint8List> _package() async {
  final box = await AesGcm.with256bits().encrypt(_plain, secretKey: SecretKey(_key), nonce: List.filled(12, 3));
  return Uint8List.fromList([...box.nonce, ...box.cipherText, ...box.mac.bytes]);
}

Future<FakeBackend> _open(WidgetTester tester, Widget w, Map<String, Object?> answers) async {
  useTallPhone(tester);
  final fake = moneyServer();
  for (final e in answers.entries) {
    fake.on('GET ${e.key}', e.value);
  }
  await tester.pumpWidget(screen(fake.services(), w));
  await tester.pumpAndSettle();
  return fake;
}

Future<void> _confirm(WidgetTester tester) async {
  await tester.tap(_yes);
  await tester.pumpAndSettle();
}

void main() {
  test('a package opens only with its key, whole, and as the checked file', () async {
    final package = await _package();
    check(await openPackage(package, _keyB64, _plainSha)).deepEquals(_plain);
    check(await openPackage(package, _keyB64, _plainSha.toUpperCase())).deepEquals(_plain);
    Future<void> fails(Future<Uint8List> f, String why) =>
      check(f).throws<WrongFile>((e) => e.has((x) => x.text, 'text').contains(why));
    await fails(openPackage(package.sublist(0, package.length - 1), _keyB64, _plainSha), 'cut off');
    await fails(openPackage(Uint8List(5), _keyB64, _plainSha), 'cut off');
    await fails(openPackage(package, base64Encode(List.filled(32, 8)), _plainSha), 'did not open');
    await fails(openPackage(package, 'not base64!', _plainSha), 'did not open');
    await fails(openPackage(package, _keyB64, hash), 'not the file that was checked');
  });

  test('a file name cannot leave its folder', () {
    check(safeFileName('../../etc/passwd')).equals('_.._etc_passwd');
    check(safeFileName('a\u0000b.csv')).equals('a_b.csv');
    check(safeFileName('  ')).equals('agora-file');
    check(safeFileName('plankton.csv')).equals('plankton.csv');
  });

  testWidgets('browse: kind, order and words go to the server', (tester) async {
    final fake = await _open(tester, const LookThenPayScreen(), const {});
    Map<String, String> asked() => fake.last('GET /v1/lookthenpay/listings').url.queryParameters;
    await tester.tap(find.widgetWithText(ChoiceChip, 'Code'));
    await tester.pumpAndSettle();
    check(asked()['kind']).equals('code');
    await tester.enterText(find.widgetWithText(TextField, 'Search listings'), ' sea ');
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pumpAndSettle();
    check(asked()).deepEquals({'kind': 'code', 'q': 'sea', 'sort': 'new'});
    expect(find.text('Not listed'), findsOne);
    await tester.tap(find.widgetWithText(Tab, 'Selling'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(ChoiceChip, 'My listings'));
    await tester.pumpAndSettle();
    check(asked()['mine']).equals('true');
  });

  testWidgets("a listing says that buying is on the website, and can be reported", (tester) async {
    final fake = await _open(tester, const ListingScreen(listingId: 'l1'), const {});
    fake.on('POST /v1/lookthenpay/listings/l1/report', <String, Object?>{});
    expect(find.textContaining('Buying is done on the Agora website'), findsOne);
    expect(find.text('The file has at least 100 rows'), findsOne);
    await tester.tap(find.text('Report this listing'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Send report'));
    await tester.pumpAndSettle();
    check(count(fake, 'POST /v1/lookthenpay/listings/l1/report')).equals(1);
  });

  testWidgets('my purchase from the listing', (tester) async {
    await _open(tester, const ListingScreen(listingId: 'l1'),
      {'/v1/lookthenpay/listings/l1': listing({'my_purchase_id': 'b1'})});
    await tester.tap(find.text('Open my purchase'));
    await tester.pumpAndSettle();
    expect(find.text('Ready to check'), findsOne);
  });

  testWidgets('the seller edits, takes off, lists again and deletes', (tester) async {
    final fake = await _open(tester, const ListingScreen(listingId: 'l2'), const {});
    for (final r in ['PATCH $_l', 'POST $_l/withdraw', 'POST $_l/relist', 'DELETE $_l']) {
      fake.on(r, <String, Object?>{});
    }
    await tester.tap(find.text('Edit'));
    await tester.pumpAndSettle();
    final price = find.widgetWithText(TextFormField, 'Price in USD');
    await tester.enterText(price, 'free');
    await tester.pump();
    check(tester.widget<FilledButton>(_yes).onPressed).isNull();
    await tester.enterText(price, '30.50');
    await tester.pump();
    await _confirm(tester);
    check(fake.lastBody('PATCH $_l')['price_minor']).equals(3050);
    await tester.tap(find.text('Take off the market'));
    await tester.pumpAndSettle();
    fake.on('GET $_l', listing({'id': 'l2', 'mine': true, 'state': 'withdrawn'}));
    await _confirm(tester);
    await tester.tap(find.text('List it again'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Delete'));
    await tester.pumpAndSettle();
    check(count(fake, 'DELETE $_l')).equals(0);
    await _confirm(tester);
    check(calls(fake)).contains('POST $_l/withdraw');
    check(calls(fake)).contains('POST $_l/relist');
    check(count(fake, 'DELETE $_l')).equals(1);
  });

  testWidgets('checking the claims asks first, then shows the result', (tester) async {
    final fake = await _open(tester, const PurchaseScreen(purchaseId: 'b1'), const {});
    fake.routes['POST $_p/check'] = (_) {
      fake.on('GET $_p', purchase({'state': 'refunded', 'money': 'refunded', 'next': 'done', 'can_stop': false,
        'results': {'a1': true, 'a2': false}}));
      return <String, Object?>{};
    };
    await tester.tap(find.widgetWithText(FilledButton, 'Check the claims'));
    await tester.pumpAndSettle();
    check(count(fake, 'POST $_p/check')).equals(0);
    await _confirm(tester);
    expect(find.text('Refunded'), findsAny);
    expect(find.text('No values are missing: did not pass'), findsOne);
    expect(find.text('The file has at least 100 rows: passed'), findsOne);
  });

  testWidgets('stopping a purchase says where the money goes', (tester) async {
    final fake = await _open(tester, const PurchaseScreen(purchaseId: 'b1'), const {});
    fake.on('POST $_p/abandon', <String, Object?>{});
    await tester.tap(find.text('Stop and return the money'));
    await tester.pumpAndSettle();
    expect(find.textContaining('25.00\u00a0USD back and the file is erased'), findsOne);
    await _confirm(tester);
    check(count(fake, 'POST $_p/abandon')).equals(1);
  });

  testWidgets('paid steps are on the website', (tester) async {
    for (final (next, role, says) in [('pay', 'buyer', 'Paying is done on the Agora website'),
        ('hand_over', 'seller', 'Handing over is done on the Agora website'),
        ('wait_for_payment', 'seller', 'set up on the Agora website')]) {
      await _open(tester, PurchaseScreen(key: ValueKey(next), purchaseId: 'b1'), {_p: purchase({'next': next,
        'role': role, 'money': 'waiting'})});
      expect(find.textContaining(says), findsOne);
    }
  });

  group('saving the file', () {
    final saved = <(String, Uint8List)>[];
    var accept = true;
    late Uint8List package;

    setUp(() async {
      saved.clear();
      accept = true;
      package = await _package();
      final (save, open) = (saveMoneyFile, openInBackground);
      saveMoneyFile = (name, bytes) async {
        saved.add((name, bytes));
        return accept;
      };
      openInBackground = openPackage;
      addTearDown(() { saveMoneyFile = save; openInBackground = open; });
    });

    Future<FakeBackend> go(WidgetTester tester, {String? sha, String key = ''}) async {
      final fake = await _open(tester, const PurchaseScreen(purchaseId: 'b1'),
        {_p: readyToSave({'artifact_sha256': sha ?? _plainSha}), '$_p/key': {'key_b64': key.isEmpty ? _keyB64 : key}});
      fake.routes['GET $_p/file'] = (_) => http.Response.bytes(package, 200);
      fake.on('POST $_p/received', <String, Object?>{});
      await tester.runAsync(() async {
        await tester.tap(find.text('Save the file'));
        for (var i = 0; i < 50 && saved.isEmpty; i++) {
          await Future<void>.delayed(const Duration(milliseconds: 20));
        }
      });
      await tester.pumpAndSettle();
      return fake;
    }

    testWidgets('opened, compared, saved, and only then reported as received', (tester) async {
      final fake = await go(tester);
      check(saved.single.$1).equals('plankton.csv');
      check(saved.single.$2).deepEquals(_plain);
      check(count(fake, 'POST $_p/received')).equals(1);
      expect(find.textContaining('exactly the file that was checked'), findsOne);
    });

    testWidgets('backing out of saving is not received', (tester) async {
      accept = false;
      final fake = await go(tester);
      check(count(fake, 'POST $_p/received')).equals(0);
      expect(find.text('Save the file'), findsOne);
    });

    testWidgets('a different file is not saved', (tester) async {
      final fake = await go(tester, sha: hash);
      check(saved).isEmpty();
      check(count(fake, 'POST $_p/received')).equals(0);
      expect(find.textContaining('This is not the file that was checked'), findsOne);
    });

    testWidgets('a big file is for a computer', (tester) async {
      await _open(tester, const PurchaseScreen(purchaseId: 'b1'), {_p: readyToSave({'package': {'size': 90000000},
        'descriptor': {'file_name': 'big.zip', 'file_size': 90000000}})});
      expect(find.textContaining('too much to open on a phone'), findsOne);
      expect(find.text('Save the file'), findsNothing);
    });
  });
}
