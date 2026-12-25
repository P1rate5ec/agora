import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/features/features_hub.dart';
import 'package:zulip/agora/ip/api.dart';
import 'package:zulip/agora/ip/check_proof.dart';
import 'package:zulip/agora/ip/clean_title.dart';
import 'package:zulip/agora/ip/files.dart';
import 'package:zulip/agora/ip/ip.dart';
import 'package:zulip/agora/ip/ledger.dart';
import 'package:zulip/agora/ip/ledger_agreement.dart';
import 'package:zulip/agora/ip/proof.dart';
import 'package:zulip/agora/ip/record.dart';
import 'package:zulip/agora/ip/registry.dart';
import 'package:zulip/agora/ip/registry_new.dart';
import 'package:zulip/agora/ip/seal_detail.dart';
import 'package:zulip/agora/ip/seal_new.dart';
import 'package:zulip/agora/ip/seals.dart';
import 'package:zulip/agora/ip/title_page.dart';
import 'package:zulip/agora/links.dart';
import 'package:zulip/agora/api/agora_models.dart';
import 'package:zulip/agora/screens/group_detail.dart';

import 'fake_http.dart';
import 'ip_everything.dart';
import 'ip_openapi.dart';
import 'ip_screens_test.dart' show show;
import 'screen_helpers.dart' show calls, count;

/// Everything that was sent matches the API contract, and no file content went out.
void checkSent(FakeBackend fake) {
  for (final r in fake.requests.where((r) => r.method != 'GET')) {
    check(contractProblem(r)).isNull();
    check(r.body).not((b) => b.contains(soil.trim()));
    check(r.body).not((b) => b.contains(base64Encode(utf8.encode(soil))));
  }
}

Future<void> tap(WidgetTester tester, String key) async {
  await tester.tap(find.byKey(Key(key)));
  await tester.pumpAndSettle();
}

Future<void> choose(WidgetTester tester, Finder row, String option) async {
  await tester.tap(row);
  await tester.pumpAndSettle();
  await tester.tap(find.widgetWithText(SimpleDialogOption, option));
  await tester.pumpAndSettle();
}

FakeBackend server() {
  final fake = ipServer();
  for (final path in ['/seal/hash', '/seal/payload', '/ipregistry/records', '/ipregistry/titles']) {
    fake.on('POST /v1$path', {'seal_id': 's1', 'id': path.endsWith('titles') ? 't1' : 'r1'});
  }
  return fake;
}

void main() {
  late FakeFiles files;
  setUp(() => ipFiles = files = FakeFiles());

  group('seals', () {
    testWidgets('a file is sealed by its blinded fingerprint; the file stays here', (tester) async {
      final fake = server();
      await show(tester, fake, const NewSealScreen());
      await tap(tester, 'seal-submit');
      expect(find.text('Choose the file you want to seal.'), findsOneWidget);
      await tap(tester, 'pick-the file');
      await tap(tester, 'seal-submit');
      final body = fake.lastBody('POST /v1/seal/hash');
      final salt = body['salt']! as String;
      check(isHex64(salt)).isTrue();
      check(body['sha256']).equals(blind(textSha256(soil), salt));
      check(body['title']).equals('soil.txt');
      check(body['release_policy']).isNull();
      expect(find.byType(SealScreen), findsOneWidget);
      checkSent(fake);
    });

    testWidgets('keeping the code yourself: it is only in the file you save, never sent', (tester) async {
      final fake = server()..on('GET /v1/seal/s1/proof', {'format': 'agora-seal-proof/v1'});
      await show(tester, fake, const NewSealScreen());
      await tap(tester, 'choice-text');
      await tester.enterText(find.byKey(const Key('seal-text')), 'My idea about drip lines');
      await tap(tester, 'choice-me');
      await tap(tester, 'seal-submit');
      final body = fake.lastBody('POST /v1/seal/hash');
      check(body.containsKey('salt')).isFalse();
      check(jsonEncode(body['meta'])).not((b) => b.contains('drip'));
      // The text is named after its first words, as on the web; nothing else of it may travel.
      expect(tester.widget<OutlinedButton>(find.byKey(const Key('saved-continue'))).onPressed, isNull);
      files.shareWorks = false;
      await tap(tester, 'save-code');
      expect(tester.widget<OutlinedButton>(find.byKey(const Key('saved-continue'))).onPressed, isNull);
      files.shareWorks = true;
      await tap(tester, 'save-code');
      final saved = jsonDecode(utf8.decode(files.shared.last.$2)) as Map;
      final salt = (saved['blinding'] as Map)['salt'] as String;
      check(body['sha256']).equals(blind(textSha256('My idea about drip lines'), salt));
      await tap(tester, 'saved-continue');
      expect(find.byType(SealScreen), findsOneWidget);
    });

    testWidgets('release by approval: people are chosen by name; content is only sent when asked', (tester) async {
      final fake = server();
      await show(tester, fake, const NewSealScreen());
      await tap(tester, 'pick-the file');
      await tap(tester, 'choice-people');
      await tap(tester, 'seal-submit');
      expect(find.text('Choose at least one person who has to approve.'), findsOneWidget);
      await tap(tester, 'people-Who has to approve');
      await tester.tap(find.text('Bob Reyes'));
      await tester.pumpAndSettle();
      await tap(tester, 'seal-keep');
      await tap(tester, 'seal-submit');
      final body = fake.lastBody('POST /v1/seal/payload');
      check(body['payload_b64']).equals(base64Encode(utf8.encode(soil)));
      check(body['release_policy']).isA<Map<String, Object?>>().deepEquals(
        {'type': 'all_of', 'approvers': ['u2'], 'k': 1, 'not_before': null, 'recipients': <Object>[]});
    });

    testWidgets('approve, share the proof, erase', (tester) async {
      final fake = ipServer()
        ..on('POST /v1/seal/s3/approve', <String, Object?>{})
        ..on('GET /v1/seal/s3/proof', {'seal_id': 's3'});
      await show(tester, fake, const SealScreen(sealId: 's3'));
      expect(find.byKey(const Key('seal-erase')), findsNothing);
      await tap(tester, 'seal-approve');
      await tap(tester, 'confirm-run');
      check(calls(fake)).contains('POST /v1/seal/s3/approve');
      await tap(tester, 'seal-proof');
      check(files.shared.single.$1).equals('Soil-protocol-proof.json');
      checkSent(fake);
    });

    testWidgets('check in and get released content', (tester) async {
      final fake = ipServer()
        ..on('GET /v1/seal/s1', seal(type: 'inactivity'))
        ..on('POST /v1/seal/s1/check-in', <String, Object?>{})
        ..on('GET /v1/seal/s1/payload', {'payload_b64': base64Encode([1, 2, 3]), 'filename': 'data.bin'});
      await show(tester, fake, const SealScreen(sealId: 's1'));
      await tap(tester, 'seal-check-in');
      check(calls(fake)).contains('POST /v1/seal/s1/check-in');
      await tap(tester, 'seal-content');
      check(files.shared.single.$1).equals('data.bin');
      check(files.shared.single.$2).deepEquals([1, 2, 3]);
    });

    testWidgets('a file is checked against a proof file on the phone', (tester) async {
      final real = jsonDecode(File('test/agora/fixtures/seal_proofs_v1.json').readAsStringSync()) as Map;
      final proof = Uint8List.fromList(utf8.encode(jsonEncode(real['plain'])));
      ipFiles = FakeFiles({'proof.json': proof, 'soil.txt': utf8.encode(soil), 'other.txt': utf8.encode('other')});
      final fake = ipServer()..on('GET /v1/seal/keys', real['keys']);
      await show(tester, fake, const CheckProofScreen());
      await tap(tester, 'pick-proof');
      expect(find.text('Now choose the original file.'), findsOneWidget);
      await tap(tester, 'pick-the original file');
      expect(find.text('The file matches the seal'), findsOneWidget);
      await tap(tester, 'pick-the original file');
      expect(find.text('This does not check out'), findsOneWidget);
      check(fake.requests.map((r) => r.method).toSet()).deepEquals({'GET'});
    });

    testWidgets('something that is not a proof file is refused in words', (tester) async {
      ipFiles = FakeFiles({'x.json': utf8.encode('[1,2]')});
      await show(tester, ipServer(), const CheckProofScreen());
      await tap(tester, 'pick-proof');
      expect(find.textContaining('proof'), findsWidgets);
      expect(find.textContaining('FormatException'), findsNothing);
    });
  });

  group('registry', () {
    testWidgets('a record is registered; going public needs the patent warning ticked', (tester) async {
      final fake = server()..on('GET /v1/ledger/groups/g1/subjects', <Object>[]);
      await show(tester, fake, const NewItemScreen());
      await tester.enterText(find.byKey(const Key('ip-name')), 'Readings');
      await tap(tester, 'pick-the file');
      await tap(tester, 'choice-public');
      expect(find.text(warning), findsOneWidget);
      await tap(tester, 'ip-register');
      expect(find.text('Read the note about patents and tick the box before making this public.'), findsOneWidget);
      check(count(fake, 'POST /v1/ipregistry/records')).equals(0);
      await tap(tester, 'publish-understood');
      await tap(tester, 'ip-register');
      final body = fake.lastBody('POST /v1/ipregistry/records');
      check(body['sha256']).equals(textSha256(soil));
      check(body['visibility']).equals('public');
      check(body['acknowledge_disclosure']).equals(true);
      checkSent(fake);
    });

    testWidgets('a title with shares: names only, 100% in basis points', (tester) async {
      final fake = server();
      await show(tester, fake, const NewItemScreen());
      await tap(tester, 'choice-title');
      await tester.enterText(find.byKey(const Key('ip-name')), 'Sensor data');
      await tap(tester, 'pick-the file');
      await tap(tester, 'people-Add an owner');
      await tester.tap(find.text('Bob Reyes'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Split evenly'));
      await tester.pumpAndSettle();
      await tap(tester, 'ip-register');
      final body = fake.lastBody('POST /v1/ipregistry/titles');
      final owners = (body['owners']! as List).cast<Map<String, Object?>>();
      check([for (final o in owners) o['share_bps']]).deepEquals([5000, 5000]);
      check([for (final o in owners) o['user_id']]).deepEquals(['u1', 'u2']);
      check(body['visibility']).equals('private');
      check(body.containsKey('acknowledge_disclosure')).isFalse();
      checkSent(fake);
    });

    testWidgets('making a record public from its page shows the warning first', (tester) async {
      final fake = ipServer()..on('PATCH /v1/ipregistry/records/r1/visibility', <String, Object?>{});
      await show(tester, fake, const RecordScreen(recordId: 'r1'));
      await tap(tester, 'record-see');
      await tap(tester, 'choice-public');
      await tap(tester, 'form-submit');
      check(count(fake, 'PATCH /v1/ipregistry/records/r1/visibility')).equals(0);
      await tap(tester, 'publish-understood');
      await tap(tester, 'form-submit');
      check(fake.lastBody('PATCH /v1/ipregistry/records/r1/visibility'))
        .deepEquals({'visibility': 'public', 'group_id': null, 'acknowledge_disclosure': true});
      checkSent(fake);
    });

    testWidgets('agreeing to a co-owner\'s wish to publish shows the warning first', (tester) async {
      final fake = ipServer()
        ..on('GET /v1/ipregistry/changes', {'changes': [change(kind: 'public')]})
        ..on('POST /v1/ipregistry/changes/ch1/agree', <String, Object?>{});
      await show(tester, fake, const RegistryScreen());
      await tap(tester, 'agree-ch1');
      expect(find.text(warning), findsOneWidget);
      expect(tester.widget<FilledButton>(find.byKey(const Key('confirm-publish'))).onPressed, isNull);
      await tap(tester, 'publish-understood');
      await tap(tester, 'confirm-publish');
      check(count(fake, 'POST /v1/ipregistry/changes/ch1/agree')).equals(1);
    });

    testWidgets('a transfer is refused or agreed only after asking', (tester) async {
      final fake = ipServer()..on('POST /v1/ipregistry/changes/ch1/refuse', <String, Object?>{})
        ..on('POST /v1/ipregistry/changes/ch1/agree', <String, Object?>{});
      await show(tester, fake, const TitleScreen(titleId: 't1'));
      await tap(tester, 'refuse-ch1');
      check(count(fake, 'POST /v1/ipregistry/changes/ch1/refuse')).equals(1);
      await tap(tester, 'agree-ch1');
      check(count(fake, 'POST /v1/ipregistry/changes/ch1/agree')).equals(0);
      await tap(tester, 'confirm-run');
      check(count(fake, 'POST /v1/ipregistry/changes/ch1/agree')).equals(1);
    });

    testWidgets('confirm, leave, version and dispute', (tester) async {
      final fake = ipServer()
        ..on('GET /v1/ipregistry/records/r1', record(owner: false, answer: true))
        ..on('POST /v1/ipregistry/records/r1/confirm', <String, Object?>{})
        ..on('POST /v1/ipregistry/titles/t1/versions', <String, Object?>{})
        ..on('POST /v1/ipregistry/titles/t1/dispute', <String, Object?>{});
      await show(tester, fake, const RecordScreen(recordId: 'r1'));
      await tap(tester, 'record-confirm');
      check(count(fake, 'POST /v1/ipregistry/records/r1/confirm')).equals(1);
      await show(tester, fake, const TitleScreen(titleId: 't1'));
      await tap(tester, 'title-version');
      await tap(tester, 'pick-the new file');
      await tap(tester, 'form-submit');
      check(fake.lastBody('POST /v1/ipregistry/titles/t1/versions')['sha256']).equals(textSha256(soil));
      await tap(tester, 'dispute');
      await tester.enterText(find.byKey(const Key('ask-text')), 'The share is wrong');
      await tester.pump();
      await tap(tester, 'ask-ok');
      check(count(fake, 'POST /v1/ipregistry/titles/t1/dispute')).equals(1);
      checkSent(fake);
    });
  });

  group('clean title', () {
    testWidgets('pick an item by name and run; findings are in words', (tester) async {
      final fake = ipServer()..on('POST /v1/cleantitle/check', {'report_id': 'p1'});
      await show(tester, fake, const NewCheckScreen());
      await tap(tester, 'ct-run');
      expect(find.text('Choose the item.'), findsOneWidget);
      await choose(tester, find.byKey(const Key('ct-item')), 'Calibrated soil sensor data (yours)');
      await tap(tester, 'ct-run');
      check(fake.lastBody('POST /v1/cleantitle/check'))
        .deepEquals({'item_id': 't1', 'purpose': 'commercial', 'derivative': true});
      expect(find.text('A source may not be used commercially.'), findsOneWidget);
      checkSent(fake);
    });

    testWidgets('history opens a report; an outdated one says so', (tester) async {
      final fake = ipServer()..on('GET /v1/cleantitle/reports/p1', report(stale: true));
      await show(tester, fake, const CleanTitleScreen());
      await tester.tap(find.text('Calibrated soil sensor data'));
      await tester.pumpAndSettle();
      expect(find.text('Out of date'), findsOneWidget);
      await tap(tester, 'ct-share');
      check(utf8.decode(files.shared.single.$2)).contains('Not legal advice.');
    });
  });

  group('ledger', () {
    testWidgets('log work, confirm and object', (tester) async {
      final fake = ipServer()
        ..on('POST /v1/ledger/contributions', <String, Object?>{})
        ..on('POST /v1/ledger/contributions/c1/review', <String, Object?>{});
      await show(tester, fake, const LedgerScreen());
      await tap(tester, 'confirm-c1');
      check(fake.lastBody('POST /v1/ledger/contributions/c1/review')).deepEquals({'verdict': 'confirm', 'note': ''});
      await tap(tester, 'dispute-c1');
      expect(tester.widget<FilledButton>(find.byKey(const Key('ask-ok'))).onPressed, isNull);
      await tester.enterText(find.byKey(const Key('ask-text')), 'Not in March');
      await tester.pump();
      await tap(tester, 'ask-ok');
      check(fake.lastBody('POST /v1/ledger/contributions/c1/review'))
        .deepEquals({'verdict': 'dispute', 'note': 'Not in March'});
      await tap(tester, 'add-work');
      await tester.enterText(find.byKey(const Key('work-text')), 'Cleaned the data');
      await tap(tester, 'pick-a file (optional)');
      await tap(tester, 'form-submit');
      final body = fake.lastBody('POST /v1/ledger/contributions');
      check(body['group_id']).equals('g1');
      check(body['subject_id']).equals('Soil paper');
      check(body['hashes']).isA<List<Object?>>().deepEquals([textSha256(soil)]);
      checkSent(fake);
    });

    testWidgets('credit statement is copied and shared', (tester) async {
      final fake = ipServer()..on('GET /v1/ledger/groups/g1/credit', {'subject_id': 'Soil paper', 'confirmed': 1,
        'unconfirmed': 0, 'disputed': 0, 'statement': 'Bob Reyes: Investigation.',
        'authors': [{'name': 'Bob Reyes', 'roles': ['Investigation']}]});
      fake.on('GET /v1/ledger/groups/g1/credit-export',
        {'filename': 'credit.txt', 'content': 'Bob Reyes: Investigation.', 'media_type': 'text/plain'});
      await show(tester, fake, const LedgerScreen());
      await tester.tap(find.text('Credit'));
      await tester.pumpAndSettle();
      await tap(tester, 'credit-text');
      check(files.shared.single.$1).equals('credit.txt');
    });

    testWidgets('read, sign only after ticking, compare, end', (tester) async {
      final fake = ipServer()..on('POST /v1/ledger/agreements/a1/sign', <String, Object?>{});
      await show(tester, fake, const AgreementScreen(agreementId: 'a1'));
      expect(tester.widget<FilledButton>(find.byKey(const Key('agreement-sign'))).onPressed, isNull);
      await tap(tester, 'agreement-compare');
      expect(find.text('Added: New goal'), findsOneWidget);
      expect(find.text('Removed: Old goal'), findsOneWidget);
      await tester.pageBack();
      await tester.pumpAndSettle();
      await tap(tester, 'agreement-read');
      await tap(tester, 'agreement-sign');
      check(fake.lastBody('POST /v1/ledger/agreements/a1/sign')).deepEquals({'version': 2, 'content_sha256': sha});
      checkSent(fake);
    });

    testWidgets('a signed agreement from a group I left stays readable', (tester) async {
      final fake = ipServer()
        ..on('GET /v1/groups', <Object>[])
        ..on('GET /v1/ledger/agreements/signed', [{...agreement(), 'former_member': true}]);
      await show(tester, fake, const LedgerScreen());
      expect(find.text('Signed in groups you left'), findsOneWidget);
      expect(find.text('Our soil paper together'), findsOneWidget);
    });
  });

  group('where the screens are reached', () {
    testWidgets('Tools lists exactly the modules that are on', (tester) async {
      await show(tester, ipServer(modules: ['seal', 'ledger']), const FeaturesHub());
      expect(find.byKey(const Key('tool-seal')), findsOneWidget);
      expect(find.byKey(const Key('tool-ledger')), findsOneWidget);
      expect(find.byKey(const Key('tool-ipregistry')), findsNothing);
      expect(find.byKey(const Key('tool-cleantitle')), findsNothing);
      await tap(tester, 'tool-seal');
      expect(find.byType(SealsScreen), findsOneWidget);
    });

    for (final on in [true, false]) {
      testWidgets('a group page ${on ? 'links to' : 'hides'} the ledger', (tester) async {
        final fake = ipServer(modules: on ? ipModuleNames : const [])
          ..on('GET /v1/groups/g1', {'id': 'g1', 'name': 'Soil lab', 'role': 'member', 'member_count': 2});
        await show(tester, fake, const GroupDetailScreen(groupId: 'g1'));
        expect(find.byKey(const Key('group-ledger')), on ? findsOneWidget : findsNothing);
      });
    }

    testWidgets('notifications open the right screen', (tester) async {
      final cases = <(String, Map<String, Object?>), Type>{
        ('seal.released', {'seal_id': 's1'}): SealScreen,
        ('ipregistry.confirm', {'record_id': 'r1'}): RecordScreen,
        ('ipregistry.title', {'title_id': 't1'}): TitleScreen,
        ('cleantitle.stale', {'report_id': 'p1'}): ReportScreen,
        ('ledger.sign', {'agreement_id': 'a1'}): AgreementScreen,
        ('ledger.work', {'group_id': 'g1'}): LedgerScreen,
      };
      for (final MapEntry(key: (kind, data), value: type) in cases.entries) {
        final n = AgoraNotification.fromJson({'id': 'n', 'kind': kind, 'title': '', 'body': '', 'data': data,
          'created_at': when, 'read': false});
        final link = linkFor(n);
        await show(tester, ipServer(), Builder(builder: (context) => link!.screen!()));
        expect(find.byType(type), findsOneWidget, reason: kind);
        expect(find.text('Try again'), findsNothing, reason: kind);
        await tester.pumpWidget(const SizedBox());
      }
      check(ipLink(AgoraNotification.fromJson({'id': 'n', 'kind': 'requests.sent', 'data': <String, Object?>{}}))).isNull();
    });
  });

  test('no screen asks the member for an id or a fingerprint', () {
    final labels = RegExp(r"(labelText|hintText): '([^']*)'");
    for (final f in Directory('lib/agora/ip').listSync().whereType<File>()) {
      for (final m in labels.allMatches(f.readAsStringSync())) {
        check(RegExp(r'\b(id|ID|hash|SHA|fingerprint)\b').hasMatch(m[2]!.replaceAll(RegExp(r'\$\{[^}]*\}?'), '')), because: '${f.path}: ${m[2]}').isFalse();
      }
    }
  });
}
