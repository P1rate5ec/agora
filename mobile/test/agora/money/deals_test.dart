import 'dart:typed_data';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:image_picker/image_picker.dart' show XFile;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/money/deal_screen.dart';
import 'package:zulip/agora/money/deals_screen.dart';
import 'package:zulip/agora/money/prints.dart';

import '../fake_http.dart';
import '../screen_helpers.dart';
import 'money_fixtures.dart';

const _d = '/v1/escrow/deals/d1';
final _yes = find.byKey(const Key('ask-yes'));

/// Opens the deal page on [d]; every action answers with an empty object.
Future<FakeBackend> _open(WidgetTester tester, J d) async {
  useTallPhone(tester);
  final fake = moneyServer();
  fake.on('GET $_d', d);
  await tester.pumpWidget(screen(fake.services(), const DealScreen(dealId: 'd1')));
  await tester.pumpAndSettle();
  return fake;
}

/// The page moves on to [d] once `POST [path]` was sent.
void _then(FakeBackend fake, String path, J d) => fake.routes['POST $_d$path'] = (_) {
  fake.on('GET $_d', d);
  return <String, Object?>{};
};

bool _enabled(WidgetTester tester, Finder f) => tester.widget<ButtonStyleButton>(f).onPressed != null;

Future<void> _type(WidgetTester tester, String label, String text) async {
  await tester.enterText(find.widgetWithText(TextFormField, label), text);
  await tester.pump();
}

Future<void> _confirm(WidgetTester tester) async {
  await tester.ensureVisible(_yes);
  await tester.tap(_yes);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('the list: your turn first, finished apart', (tester) async {
    usePhone(tester);
    final fake = moneyServer();
    await tester.pumpWidget(screen(fake.services(), const DealsScreen()));
    await tester.pumpAndSettle();
    expect(find.text('Waiting for you'), findsOne);
    expect(find.text('Your turn'), findsOne);
    expect(find.text('Proofread a methods section'), findsNothing);
    await tester.tap(find.text('Finished (1)'));
    await tester.pumpAndSettle();
    expect(find.text('Proofread a methods section'), findsOne);
    await tester.tap(find.text('Open (2)'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Re-analyse the soil core dataset'));
    await tester.pumpAndSettle();
    check(count(fake, 'GET $_d')).equals(1);
  });

  testWidgets('a mediator decides a case from the list', (tester) async {
    usePhone(tester);
    final fake = moneyServer();
    fake.on('GET /v1/escrow/disputes/mine', [mediatorCase]);
    fake.on('POST /v1/escrow/disputes/x9/resolve', <String, Object?>{});
    await tester.pumpWidget(screen(fake.services(), const DealsScreen()));
    await tester.pumpAndSettle();
    await tapShown(tester, find.widgetWithText(FilledButton, 'Decide'));
    await _type(tester, 'Back to the buyer, in %', '120');
    check(_enabled(tester, _yes)).isFalse();
    await _type(tester, 'Back to the buyer, in %', '25');
    expect(find.text('25% back to the buyer, 75% to the seller.'), findsOne);
    await _confirm(tester);
    check(fake.lastBody('POST /v1/escrow/disputes/x9/resolve'))
      .deepEquals({'buyer_bps': 2500, 'seller_bps': 7500, 'reason': ''});
  });

  testWidgets('signing: only after reading, and only the terms on the screen', (tester) async {
    final fake = await _open(tester, deal());
    _then(fake, '/sign', deal({'buyer_signed': true, 'state': 'accepted'}));
    // The other side changes the terms while this page is open: the digest stays the one that was read.
    await tapShown(tester, find.text('Sign the terms'));
    check(_enabled(tester, _yes)).isFalse();
    await tester.tap(find.text('I have read every term on this page'));
    await tester.pump();
    await _confirm(tester);
    check(fake.lastBody('POST $_d/sign')).deepEquals({'terms_digest': 'digest-1'});
    expect(find.text('Signed, not paid yet', skipOffstage: false), findsAny);
  });

  testWidgets('signing an older version: the server says no, the reason shows, the new terms load', (tester) async {
    final fake = await _open(tester, deal());
    fake.routes['POST $_d/sign'] = (_) {
      fake.on('GET $_d', deal({'terms_digest': 'digest-2', 'last_change': {'by_role': 'seller', 'at': when,
        'changes': [{'field': 'total_minor', 'before': 120000, 'after': 130000}]}}));
      return refuse(409, 'The terms were changed. Read them again.');
    };
    await tapShown(tester, find.text('Sign the terms'));
    await tester.tap(find.text('I have read every term on this page'));
    await tester.pump();
    await _confirm(tester);
    expect(find.textContaining('The terms were changed'), findsOne);
    await tester.tap(find.text('Not now'));
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(find.textContaining('The seller changed the terms'), 200,
      scrollable: find.byType(Scrollable).first);
    expect(find.textContaining('Before: 1,200.00'), findsOne);
    expect(find.textContaining('Now: 1,300.00'), findsOne);
  });

  testWidgets('a double tap acts once', (tester) async {
    final fake = await _open(tester, inReview());
    _then(fake, '/milestones/m1/approve', inReview());
    await tapShown(tester, find.text('Approve'));
    await tester.tap(_yes);
    await tester.tap(_yes, warnIfMissed: false);
    await tester.pumpAndSettle();
    check(count(fake, 'POST $_d/milestones/m1/approve')).equals(1);
  });

  testWidgets('draft: sent to the other side, or discarded', (tester) async {
    final fake = await _open(tester, deal({'state': 'draft', 'seller_signed': false}));
    _then(fake, '/propose', deal());
    await tapShown(tester, find.text('Send to the other side'));
    expect(find.text('Send this deal to Grace Lindqvist?'), findsOne);
    await _confirm(tester);
    check(count(fake, 'POST $_d/propose')).equals(1);
    _then(fake, '/cancel', deal({'state': 'cancelled'}));
    await tapShown(tester, find.text('Cancel the deal'));
    await _type(tester, 'Reason for the other side (optional)', 'Found someone else');
    await _confirm(tester);
    check(fake.lastBody('POST $_d/cancel')).deepEquals({'reason': 'Found someone else'});
    expect(find.text('This deal was cancelled', skipOffstage: false), findsOne);
  });

  testWidgets('delivering: words or a file, and only the fingerprint is sent', (tester) async {
    addTearDown(() => pickMoneyFiles = () async => const []);
    pickMoneyFiles = () async => [XFile.fromData(Uint8List.fromList('abc'.codeUnits), name: 'a.csv', path: 'a.csv')];
    final fake = await _open(tester, toDeliver());
    _then(fake, '/milestones/m1/deliver', inReview({'your_role': 'seller'}));
    expect(find.textContaining('March 2024 is missing', skipOffstage: false), findsOne);
    await tapShown(tester, find.text('Deliver again'));
    check(_enabled(tester, _yes)).isFalse();
    await tester.runAsync(() async {
      await tester.tap(find.text('Choose files'));
      await Future<void>.delayed(const Duration(milliseconds: 100));
    });
    await tester.pumpAndSettle();
    await _type(tester, 'What you delivered, and where it is', ' In our chat. ');
    await _confirm(tester);
    check(fake.lastBody('POST $_d/milestones/m1/deliver')).deepEquals({'note': 'In our chat.',
      'file_hashes': ['ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad']});
    check(fake.requests.where((r) => r.body.contains('abc') && !r.body.contains('ba7816'))).isEmpty();
  });

  testWidgets('asking for changes needs words; after the last round it is gone', (tester) async {
    final fake = await _open(tester, inReview());
    _then(fake, '/milestones/m1/request-changes', inReview({'milestones': [delivered({'evidence': {
      'delivered_at': when, 'rounds': 3}})]}));
    await tapShown(tester, find.text('Ask for changes'));
    check(_enabled(tester, _yes)).isFalse();
    await _type(tester, 'What is missing or wrong, compared with the terms', 'The legend');
    await _confirm(tester);
    check(fake.lastBody('POST $_d/milestones/m1/request-changes')).deepEquals({'note': 'The legend'});
    expect(find.text('Ask for changes', skipOffstage: false), findsNothing);
    expect(find.textContaining('You asked for changes 3 times', skipOffstage: false), findsOne);
  });

  testWidgets('a step with an automatic check is paid out on it, and a failed payment is sent again', (tester) async {
    var fake = await _open(tester, inReview({'milestones': [delivered({'condition': 'hash_match',
      'params': {'sha256': hash}, 'check': {'automatic': true, 'passed': true, 'why': ''}})]}));
    _then(fake, '/milestones/m1/release-on-check', inReview({'milestones': [delivered({'state': 'payout_failed'})]}));
    expect(find.text('Approve', skipOffstage: false), findsNothing);
    await tapShown(tester, find.text('Pay out now'));
    await _confirm(tester);
    check(count(fake, 'POST $_d/milestones/m1/release-on-check')).equals(1);
    fake.on('POST $_d/milestones/m1/retry-payout', <String, Object?>{});
    await tapShown(tester, find.text('Send the payment again'));
    await _confirm(tester);
    check(count(fake, 'POST $_d/milestones/m1/retry-payout')).equals(1);
  });

  testWidgets('opening a dispute says what it does, and needs words', (tester) async {
    final fake = await _open(tester, inReview());
    _then(fake, '/dispute', disputed({'settlement': null}));
    await tapShown(tester, find.text('Open a dispute'));
    expect(find.textContaining('Nothing is paid or refunded from now on'), findsOne);
    check(_enabled(tester, _yes)).isFalse();
    await _type(tester, 'What went wrong', 'Half is missing');
    await _confirm(tester);
    check(fake.lastBody('POST $_d/dispute')).deepEquals({'statement': 'Half is missing', 'file_hashes': <Object>[]});
    await tester.scrollUntilVisible(find.text('Take the dispute back'), 200, scrollable: find.byType(Scrollable).first);
    fake.on('POST $_d/dispute/notes', <String, Object?>{});
    await tapShown(tester, find.text('Add to the case'));
    await _type(tester, 'What should be known', 'See the log');
    await _confirm(tester);
    check(fake.lastBody('POST $_d/dispute/notes')['statement']).equals('See the log');
    _then(fake, '/dispute/withdraw', inReview());
    await tapShown(tester, find.text('Take the dispute back'));
    await _confirm(tester);
    check(count(fake, 'POST $_d/dispute/withdraw')).equals(1);
  });

  testWidgets('an offer: exact amounts, accept that very offer or decline', (tester) async {
    final fake = await _open(tester, disputed());
    fake.on('POST $_d/settlement/withdraw', <String, Object?>{});
    fake.on('POST $_d/settlement/accept', <String, Object?>{});
    expect(find.textContaining('240.00', skipOffstage: false), findsAny); // 40% of 600
    await tapShown(tester, find.text('Decline'));
    check(count(fake, 'POST $_d/settlement/withdraw')).equals(1);
    await tapShown(tester, find.text('Accept the offer'));
    await _confirm(tester);
    check(fake.lastBody('POST $_d/settlement/accept')).deepEquals({'offer_id': 'o1'});
  });

  testWidgets('making an offer', (tester) async {
    final fake = await _open(tester, inReview());
    fake.on('POST $_d/settlement', <String, Object?>{});
    await tapShown(tester, find.text('Offer to end the deal'));
    await tester.tap(find.text('Divide'));
    await tester.pump();
    await _type(tester, 'Back to the buyer, in %', '12,5');
    await _confirm(tester);
    check(fake.lastBody('POST $_d/settlement')).deepEquals({'buyer_bps': 1250, 'note': ''});
  });

  testWidgets('the arbiter decides once, after choosing', (tester) async {
    final fake = await _open(tester, toDecide());
    _then(fake, '/arbiter/decide', deal({'state': 'settling', 'your_role': 'arbiter'}));
    final decide = find.widgetWithText(FilledButton, 'Decide');
    await tester.scrollUntilVisible(decide, 200, scrollable: find.byType(Scrollable).first);
    check(_enabled(tester, decide)).isFalse();
    expect(find.text('Open a dispute', skipOffstage: false), findsNothing);
    await tapShown(tester, find.text('Divide'));
    await _type(tester, 'Back to the buyer, in %', '30');
    await tapShown(tester, decide);
    expect(find.textContaining('This is final.'), findsOne);
    await _confirm(tester);
    check(fake.lastBody('POST $_d/arbiter/decide')).deepEquals({'outcome': 'split', 'buyer_bps': 3000});
  });

  testWidgets('named arbiter: accept here for a card deal, on the website for Bitcoin; decline closes', (tester) async {
    final asked = {'your_role': 'arbiter', 'buyer_id': 'u2', 'seller_id': 'u4', 'arbiter': {'user_id': 'u1',
      'status': 'nominated'}};
    final fake = await _open(tester, deal(asked));
    fake.on('POST $_d/arbiter/respond', <String, Object?>{});
    await tapShown(tester, find.text('Accept the arbiter role'));
    check(fake.lastBody('POST $_d/arbiter/respond')).deepEquals({'accept': true});
    fake.on('GET $_d', deal({...asked, 'rail': 'crypto', 'currency': 'BTC'}));
    await refresh(tester);
    expect(find.text('Accept the arbiter role', skipOffstage: false), findsNothing);
    expect(find.textContaining('needs the public key of your own wallet', skipOffstage: false), findsOne);
    await tapShown(tester, find.text('Decline'));
    await _confirm(tester);
    check(fake.lastBody('POST $_d/arbiter/respond')).deepEquals({'accept': false});
  });

  testWidgets('naming an arbiter: found by name, never one of the two sides', (tester) async {
    final fake = await _open(tester, deal({'arbiter': null}));
    fake.on('GET /v1/search', {'results': [{'type': 'people', 'id': 'u2', 'title': 'Grace Lindqvist'},
      {'type': 'people', 'id': 'u7', 'title': 'Noor Haddad'}]});
    fake.on('POST $_d/arbiter', <String, Object?>{});
    await tapShown(tester, find.text('Name an arbiter'));
    await tester.enterText(find.widgetWithText(TextField, 'Name of the member'), 'noor');
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pumpAndSettle();
    check(fake.last('GET /v1/search').url.queryParameters['type']).equals('people');
    expect(find.widgetWithText(ListTile, 'Grace Lindqvist'), findsNothing);
    await tester.tap(find.widgetWithText(ListTile, 'Noor Haddad'));
    await tester.pumpAndSettle();
    await _confirm(tester);
    check(fake.lastBody('POST $_d/arbiter')).deepEquals({'arbiter_id': 'u7'});
  });

  testWidgets('three drawn names: strike one', (tester) async {
    final fake = await _open(tester, deal({'arbiter': null, 'arbiter_draw': {'candidates': ['u3', 'u4', 'u7'],
      'available': ['u3', 'u7'], 'you_struck': null, 'done': false}}));
    fake.on('POST $_d/arbiter/strike', <String, Object?>{});
    expect(find.text('Kwame Mensah (struck by the other side)', skipOffstage: false), findsOne);
    await tapShown(tester, find.text('Strike').first);
    await _confirm(tester);
    check(fake.lastBody('POST $_d/arbiter/strike')).deepEquals({'candidate_id': 'u3'});
  });

  testWidgets('paying and Bitcoin signing are on the website, said without a button', (tester) async {
    await _open(tester, deal({'state': 'accepted', 'buyer_signed': true}));
    expect(find.textContaining('It is done on the Agora website', skipOffstage: false), findsOne);
    expect(find.textContaining('escrow'), findsNothing);
    final fake = await _open(tester, inReview({'rail': 'crypto', 'currency': 'BTC', 'spends': [{'status': 'pending',
      'needs': ['buyer', 'seller'], 'signed': ['seller'], 'any_second_key': false}],
      'milestones': [step('m1', 0, 250000, 'Write-up', {'state': 'releasing'})]}));
    await tester.pumpWidget(screen(fake.services(), const DealScreen(key: ValueKey(2), dealId: 'd1')));
    await tester.pumpAndSettle();
    expect(find.text('A Bitcoin payment waits for your signature'), findsOne);
    expect(find.textContaining('signed in your own wallet, on the Agora website'), findsOne);
  });

  testWidgets('the deal shows even when its record cannot be read', (tester) async {
    usePhone(tester);
    final fake = moneyServer();
    fake.routes['GET $_d'] = (_) => inReview();
    fake.routes['GET $_d/audit'] = (_) => refuse(500, 'x');
    fake.routes['GET $_d/receipts'] = (_) => refuse(500, 'x');
    fake.routes['GET /v1/escrow/options'] = (_) => refuse(500, 'x');
    await tester.pumpWidget(screen(fake.services(), const DealScreen(dealId: 'd1')));
    await tester.pumpAndSettle();
    expect(find.text('Look at the delivery'), findsOne);
    await tester.scrollUntilVisible(find.textContaining('The history could not be loaded'), 300,
      scrollable: find.byType(Scrollable).first);
  });
}
