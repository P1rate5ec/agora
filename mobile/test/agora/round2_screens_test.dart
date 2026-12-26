/// The phone's side of the round 2 API changes: picked copies are cleared, the patent note is asked before new words
/// go public, a seller sees their fees and what passes on, long canons load on, and a published record can be reported.
library;

import 'dart:io';

import 'package:checks/checks.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/ip/files.dart';
import 'package:zulip/agora/ip/record.dart';
import 'package:zulip/agora/money/deal_screen.dart';
import 'package:zulip/agora/social/settle_detail.dart';
import 'package:zulip/agora/social/tickle_detail.dart';

import 'ip_everything.dart' hide when;
import 'money/money_fixtures.dart';
import 'screen_helpers.dart';
import 'social/fixtures.dart' hide when;

Future<void> _tap(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

void main() {
  test('only the picker\'s own copies count, and only those are deleted', () async {
    const android = TargetPlatform.android, ios = TargetPlatform.iOS;
    check(isPickerCopy('/data/user/0/app/cache/file_picker/1/a.csv', android)).isTrue();
    check(isPickerCopy('/storage/emulated/0/Download/a.csv', android)).isFalse();
    check(isPickerCopy('/data/user/0/app/cache/file_picker/../../files/db', android)).isFalse();
    check(isPickerCopy('/var/mobile/Containers/Data/Application/X/tmp/a.csv', ios)).isTrue();
    check(isPickerCopy('/var/mobile/Containers/Data/Application/X/Documents/a.csv', ios)).isFalse();
    check(isPickerCopy('/tmp/a.csv', TargetPlatform.linux)).isFalse();

    final dir = Directory.systemTemp.createTempSync('pick');
    addTearDown(() => dir.deleteSync(recursive: true));
    final copy = File('${dir.path}/cache/file_picker/a.csv')..createSync(recursive: true);
    final own = File('${dir.path}/a.csv')..createSync();
    debugDefaultTargetPlatformOverride = TargetPlatform.android;
    addTearDown(() => debugDefaultTargetPlatformOverride = null);
    await discardPickedCopy(copy.path);
    await discardPickedCopy(own.path);
    await discardPickedCopy(copy.path); // already gone: no error
    check(copy.existsSync()).isFalse();
    check(own.existsSync()).isTrue();
    debugDefaultTargetPlatformOverride = null;
  });

  testWidgets('new words on a public record need the patent note', (tester) async {
    useTallPhone(tester);
    final fake = ipServer()..on('GET /v1/ipregistry/records/r1', record(more: {'visibility': 'public'}))
      ..on('PATCH /v1/ipregistry/records/r1', record());
    final s = fake.services();
    await s.launchFeatures.refresh();
    await tester.pumpWidget(screen(s, const RecordScreen(recordId: 'r1')));
    await tester.pumpAndSettle();
    await _tap(tester, find.byKey(const Key('record-edit')));
    expect(find.byKey(const Key('publish-understood')), findsNothing);
    await tester.enterText(find.byType(TextField).first, 'A new public title');
    await tester.pumpAndSettle();
    await _tap(tester, find.text('Save'));
    check(fake.requests.where((r) => r.method == 'PATCH')).isEmpty();
    await _tap(tester, find.byKey(const Key('publish-understood')));
    await _tap(tester, find.text('Save'));
    check(fake.lastBody('PATCH /v1/ipregistry/records/r1')['acknowledge_disclosure']).equals(true);
  });

  testWidgets('a seller sees their open fees and what passes to the buyer before signing', (tester) async {
    useTallPhone(tester);
    final fake = moneyServer()
      ..on('GET /v1/escrow/deals/d1', deal({'your_role': 'seller', 'seller_id': 'u1', 'buyer_id': 'u4',
        'buyer_signed': true, 'seller_signed': false, 'card': {'deliverable': 'A report',
          'licence': {'ipregistry_record_ids': ['t1'], 'transfer_share_bps': 5000}}}))
      ..on('GET /v1/ipregistry/titles/t1', {'id': 't1', 'title': 'Soil sensor data'})
      ..on('GET /v1/escrow/fees', {'lines': [{'id': 'f1', 'deal_title': 'An earlier job', 'amount_minor': 1200,
        'currency': 'USD', 'status': 'due', 'at': when}]});
    await tester.pumpWidget(screen(fake.services(), const DealScreen(dealId: 'd1')));
    await tester.pumpAndSettle();
    expect(find.text('Your fees to Agora, still open', skipOffstage: false), findsOne);
    expect(find.textContaining('12.00', skipOffstage: false), findsAny);
    expect(find.text('Ownership', skipOffstage: false), findsAny);
    expect(find.textContaining('50% of Soil sensor data passes', skipOffstage: false), findsAny);
  });

  testWidgets('the rest of a long canon loads on request', (tester) async {
    final fake = social()
      ..on('GET /v1/tickles/t1', {...tickleJson(), 'canon_total': 3, 'canon_next': 2})
      ..on('GET /v1/tickles/t1/canon', {'items': [{'id': 'c3', 'position': 3, 'text': 'They never repeat.',
        'author_name': 'Ada', 'by_agent': false, 'removed': false, 'hidden': false, 'history': <Object>[]}],
        'next_after': null});
    await show(tester, fake, const TickleScreen(tickleId: 't1'));
    await _tap(tester, find.textContaining('Load more of the canon'));
    expect(find.textContaining('They never repeat.'), findsOne);
    expect(find.textContaining('Load more of the canon'), findsNothing);
    check(fake.last('GET /v1/tickles/t1/canon').url.queryParameters['after']).equals('2');
  });

  testWidgets('a published record can be reported; an unpublished one has no button', (tester) async {
    final fake = social()
      ..on('GET /v1/settleit/disputes/d1', {...disputeJson(status: 'resulted'), 'publish_consent': ['u1', 'u2']})
      ..on('POST /v1/settleit/reports/d1', <String, Object?>{});
    await show(tester, fake, const DisputeScreen(disputeId: 'd1'));
    await _tap(tester, find.text('Report this record'));
    await tester.enterText(find.byType(TextField).last, 'It names someone.');
    await tester.pumpAndSettle();
    await tester.tap(find.byType(FilledButton).last);
    await tester.pumpAndSettle();
    check(fake.lastBody('POST /v1/settleit/reports/d1')).deepEquals({'details': 'It names someone.'});

    final other = social()..on('GET /v1/settleit/disputes/d1', disputeJson(status: 'resulted'));
    await tester.pumpWidget(const SizedBox());
    await show(tester, other, const DisputeScreen(disputeId: 'd1'));
    expect(find.text('Report this record'), findsNothing);
  });
}
