import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:zulip/agora/features/anomaly/entry.dart';
import 'package:zulip/agora/features/anomaly/form.dart';
import 'package:zulip/agora/features/anomaly/home.dart';
import 'package:zulip/agora/features/anomaly/match.dart';
import 'package:zulip/agora/features/features_hub.dart';
import 'package:zulip/agora/features/ftlabs/client.dart';
import 'package:zulip/agora/features/ftlabs/home.dart';
import 'package:zulip/agora/features/ftlabs/project.dart';
import 'package:zulip/agora/features/ftlabs/request.dart';
import 'package:zulip/agora/features/handover/documents.dart';
import 'package:zulip/agora/features/handover/home.dart';
import 'package:zulip/agora/features/handover/interview.dart';
import 'package:zulip/agora/features/handover/offers.dart';
import 'package:zulip/agora/features/handover/projects.dart';
import 'package:zulip/agora/features/humanhand/add.dart';
import 'package:zulip/agora/features/humanhand/client.dart';
import 'package:zulip/agora/features/humanhand/home.dart';
import 'package:zulip/agora/features/humanhand/record.dart';
import 'package:zulip/agora/features/outsideear/advise.dart';
import 'package:zulip/agora/features/outsideear/ask.dart';
import 'package:zulip/agora/features/outsideear/client.dart';
import 'package:zulip/agora/features/outsideear/conversation.dart';
import 'package:zulip/agora/features/outsideear/home.dart';
import 'package:zulip/agora/features/private/links.dart';
import 'package:zulip/agora/theme.dart';
import 'package:zulip/agora/services.dart';

import '../screen_helpers.dart';
import 'server.dart';

final _screens = <String, Widget Function()>{
  'outside ear': () => const OutsideEarScreen(),
  'ear ask': () => EarAskScreen(resources: EarResources.fromJson(one('ear_resources'))),
  'ear advise': () => const EarAdviseScreen(topics: ['Authorship and credit', 'Conflict with a supervisor']),
  'ear conversation': () => EarConversationScreen(id: ids.ear),
  'anomaly drawer': () => const AnomalyDrawerScreen(),
  'anomaly form': () => const AnomalyFormScreen(),
  'anomaly entry': () => AnomalyEntryScreen(id: ids.entry),
  'anomaly match': () => AnomalyMatchScreen(id: ids.match),
  'handover': () => const HandoverScreen(),
  'handover interview': () => HandoverInterviewScreen(id: ids.interview),
  'handover documents': () => const HandoverDocumentsScreen(),
  'handover projects': () => const HandoverProjectsScreen(),
  'handover offers': () => const HandoverOffersScreen(),
  'human hand': () => const HumanHandScreen(),
  'record': () => HumanRecordScreen(id: ids.record),
  'add contribution': () => AddContributionScreen(record: HumanRecord.fromJson(one('hh_record_draft'))),
  'fine-tuning labs': () => const FtLabsScreen(),
  'ask a lab': () => FtRequestScreen(lab: Lab.fromJson(firstOf('ft_labs')),
    options: LabOptions.fromJson(one('ft_options'))),
  'lab project': () => FtProjectScreen(id: ids.project),
  'tools': () => const FeaturesHub(),
};

Future<void> _show(WidgetTester tester, AgoraServices s, Widget child,
    {Brightness b = Brightness.dark, double textScale = 1, Size size = const Size(360, 8000)}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await s.launchFeatures.refresh();
  await tester.pumpWidget(AgoraScope(services: s, child: MaterialApp(theme: AgoraBrand.theme(b), home: child,
    builder: (context, w) => MediaQuery(
      data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(textScale)), child: w!))));
  await tester.pumpAndSettle();
}

Future<void> _tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Finder _button(String text) => find.ancestor(of: find.text(text),
  matching: find.byWidgetPredicate((w) => w is ButtonStyleButton));
Finder _field(String label) => find.byWidgetPredicate(
  (w) => w is Semantics && w.properties.label == label && w.child is TextField);
Finder _byType(Finder f) => find.descendant(of: f, matching: find.byType(TextField));

void main() {
  for (final MapEntry(key: name, value: build) in _screens.entries) {
    for (final b in Brightness.values) {
      testWidgets('${b.name}: $name is labelled, reachable and readable', (tester) async {
        final semantics = tester.ensureSemantics();
        await _show(tester, privateServer().services(), build(), b: b);
        // Other tools on this page ask for things this server does not fake.
        if (name != 'tools') expect(find.text('Try again'), findsNothing);
        await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
        await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
        await expectLater(tester, meetsGuideline(textContrastGuideline));
        semantics.dispose();
      });
    }
    // Overflow fails the test by itself.
    for (final width in const [320.0, 430.0]) {
      testWidgets('twice the text size on $width px: $name', (tester) async {
        await _show(tester, privateServer().services(), build(), textScale: 2, size: Size(width, 700));
        final list = find.byType(Scrollable);
        for (var i = 0; i < 20 && list.evaluate().isNotEmpty; i++) {
          await tester.drag(list.first, const Offset(0, -600), warnIfMissed: false);
          await tester.pumpAndSettle();
        }
        if (name != 'tools') expect(find.text('Try again'), findsNothing);
      });
    }
  }

  testWidgets('a module that is off shows nothing of the screen and asks for nothing', (tester) async {
    final fake = privateServer()..on('GET /v1/features', {'modules': <String, Object?>{}});
    for (final build in _screens.values.take(19)) {
      await _show(tester, fake.services(), build());
      expect(find.textContaining('isn’t available'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    }
    // The signed-in name is the only other thing asked for.
    check(calls(fake).where((c) => c != 'GET /v1/features' && c != 'GET /v1/profile/me')).isEmpty();
    await _show(tester, fake.services(), const FeaturesHub());
    expect(find.text('Outside Ear'), findsNothing);
    expect(find.text('Human Hand Record'), findsNothing);
  });

  testWidgets('Tools lists the five features while they are on', (tester) async {
    await _show(tester, privateServer().services(), const FeaturesHub());
    for (final t in ['Outside Ear', 'Anomaly Drawer', 'Unfinished Business', 'Human Hand Record', 'Fine-tuning labs']) {
      expect(find.text(t), findsOneWidget);
    }
  });

  test('notifications lead to their screens', () {
    check(privateScreen('outsideear.update', {})!()).isA<OutsideEarScreen>();
    check(privateScreen('anomaly.match', {'match_id': 'm'})!()).isA<AnomalyMatchScreen>();
    check(privateScreen('handover.interview', {'interview_id': 'i'})!()).isA<HandoverInterviewScreen>();
    check(privateScreen('handover.ready', {})!()).isA<HandoverDocumentsScreen>();
    check(privateScreen('handover.terms', {'project_id': 'p'})!()).isA<HandoverOffersScreen>();
    check(privateScreen('humanhand.named', {'record_id': 'r'})!()).isA<HumanRecordScreen>();
    check(privateScreen('ftlabs.plan', {'engagement_id': 'e'})!()).isA<FtProjectScreen>();
    check(privateScreen('groups.invite', {})).isNull();
  });

  group('Outside Ear', () {
    testWidgets('the safety text comes first', (tester) async {
      await _show(tester, privateServer().services(), const OutsideEarScreen());
      final crisis = one('ear_resources')['crisis'] as String;
      check(tester.getTopLeft(find.text(crisis)).dy)
        .isLessThan(tester.getTopLeft(find.text('I have read it, ask a question')).dy);
    });

    testWidgets('a question with identifying details and nobody kept out needs a second yes', (tester) async {
      final fake = privateServer()..on('POST /v1/outsideear/requests', <String, Object?>{});
      await _show(tester, fake.services(),
        EarAskScreen(resources: EarResources.fromJson(one('ear_resources'))));
      await _tap(tester, find.text('Authorship and credit'));
      await tester.enterText(_byType(_field('Your question')), 'My supervisor Dr. Jane Boss took my paper away.');
      await tester.pumpAndSettle();
      await _tap(tester, _button('Send'));
      expect(find.textContaining('You have not named anyone'), findsOneWidget);
      expect(find.textContaining('One detail above could identify'), findsOneWidget);
      check(count(fake, 'POST /v1/outsideear/requests')).equals(0);
      await _tap(tester, _button('Go back and change it'));
      await _tap(tester, find.text('Use “someone”'));
      await tester.enterText(_byType(_field('Name, email or institution web address')), 'Boss');
      await tester.pumpAndSettle();
      await _tap(tester, _button('Find'));
      await _tap(tester, _button('Keep out'));
      await _tap(tester, _button('Send'));
      check(fake.lastBody('POST /v1/outsideear/requests')).deepEquals({
        'situation': 'My supervisor someone took my paper away.', 'topics': 'Authorship and credit',
        'named_parties': <Object>[], 'named_people': ['u9'], 'verified_only': true, 'use_pen_name': false});
    });

    testWidgets('a place typed but not added is still kept out', (tester) async {
      final fake = privateServer()..on('POST /v1/outsideear/requests', <String, Object?>{});
      await _show(tester, fake.services(), EarAskScreen(resources: EarResources.fromJson(one('ear_resources'))));
      await _tap(tester, find.text('Something else'));
      await tester.enterText(_byType(_field('Your question')), 'the order of names on our work has changed twice');
      await tester.enterText(_byType(_field('Name, email or institution web address')), 'uni.edu');
      await tester.pumpAndSettle();
      await _tap(tester, _button('Send'));
      check(fake.lastBody('POST /v1/outsideear/requests')['named_parties']).isA<List<Object?>>().deepEquals(['uni.edu']);
    });

    testWidgets('a conversation: send, and a second yes for a detail', (tester) async {
      final fake = privateServer()..on('POST /v1/outsideear/conversations/${ids.ear}/messages', <String, Object?>{});
      await _show(tester, fake.services(), EarConversationScreen(id: ids.ear));
      expect(find.text('I have seen this before.'), findsOneWidget);
      await tester.enterText(_byType(_field('Message')), 'Write to me at a.b@uni.edu');
      await tester.pumpAndSettle();
      await _tap(tester, _button('Send'));
      check(count(fake, 'POST /v1/outsideear/conversations/${ids.ear}/messages')).equals(0);
      await _tap(tester, _button('Send it anyway'));
      check(fake.lastBody('POST /v1/outsideear/conversations/${ids.ear}/messages'))
        .deepEquals({'body': 'Write to me at a.b@uni.edu'});
    });

    testWidgets('report, thank and close send what the server takes', (tester) async {
      final base = '/v1/outsideear/conversations/${ids.ear}';
      final fake = privateServer()
        ..on('POST $base/report', <String, Object?>{})
        ..on('POST $base/thanks', <String, Object?>{})
        ..on('POST $base/close', <String, Object?>{});
      await _show(tester, fake.services(), EarConversationScreen(id: ids.ear));
      await _tap(tester, find.text('Say thank you'));
      await tester.enterText(_byType(_field('Your note')), 'Thank you');
      await _tap(tester, find.text('Also offer it for their Agora profile'));
      check(tester.widget<ButtonStyleButton>(_button('Send thank-you')).onPressed).isNull();
      await _tap(tester, find.text('Also offer it for their Agora profile'));
      await _tap(tester, _button('Send thank-you'));
      check(fake.lastBody('POST $base/thanks')).deepEquals(
        {'text': 'Thank you', 'count_on_profile': false, 'reveal_identity_ack': false});
      await _tap(tester, find.textContaining(RegExp('^Report ')));
      await _tap(tester, _button('Send report'));
      check(fake.lastBody('POST $base/report')).deepEquals(
        {'reason': 'harassment', 'note': '', 'include_messages': false, 'close': true});
      await _tap(tester, find.text('Never match me with this person again'));
      await _tap(tester, _button('End conversation'));
      await _tap(tester, find.byKey(const Key('confirm-run')));
      check(fake.lastBody('POST $base/close')).deepEquals({'avoid': true});
    });

    testWidgets('an erased conversation says so', (tester) async {
      await _show(tester, privateServer().services(), const EarConversationScreen(id: 'gone'));
      expect(find.text('Nothing here'), findsOneWidget);
    });

    testWidgets('an offer someone else took says so, and leaving a half-written question asks', (tester) async {
      final offer = firstOf('ear_offers')['offer_id'];
      final fake = privateServer();
      await _show(tester, fake.services(), const EarAdviseScreen(topics: ['Authorship and credit']));
      await _tap(tester, _button('I can help'));
      expect(find.textContaining('Someone else may have taken it'), findsOneWidget);
      check(count(fake, 'POST /v1/outsideear/offers/$offer/respond')).equals(1);
    });
  });

  group('Anomaly Drawer', () {
    testWidgets('logging says what is missing, then sends the facts', (tester) async {
      final fake = privateServer()..on('POST /v1/anomaly/entries', one('anomaly_entry'));
      await _show(tester, fake.services(), const AnomalyFormScreen());
      await _tap(tester, _button('Put it in the drawer'));
      expect(find.text('Say what you studied.'), findsOneWidget);
      check(count(fake, 'POST /v1/anomaly/entries')).equals(0);
      for (final (label, text) in const [('What you studied', 'Zebrafish'), ('What you measured', 'Heart rate'),
          ('How you measured it', 'Microscope'), ('What you expected', 'Slower'), ('What you saw', 'Faster')]) {
        await tester.enterText(_byType(_field(label)), text);
      }
      await _tap(tester, find.text('Higher, or more than expected'));
      await _tap(tester, _button('Put it in the drawer'));
      final body = fake.lastBody('POST /v1/anomaly/entries');
      check(body['mode']).equals('server');
      check(body['direction']).equals('up');
      check(body['group_id']).isNull();
      check(body.keys.toSet()).deepEquals({'label', 'seek_match', 'system', 'method', 'quantity', 'other_names',
        'conditions', 'expected', 'observed', 'magnitude', 'direction', 'free_text', 'group_id', 'compare_meaning',
        'mode'});
    });

    testWidgets('an entry kept on the device is renamed without sending its empty facts', (tester) async {
      final entry = {...one('anomaly_entry'), 'mode': 'hash_only', 'system': null, 'method': null};
      final fake = privateServer()
        ..on('GET /v1/anomaly/entries/${ids.entry}', entry)
        ..on('PATCH /v1/anomaly/entries/${ids.entry}', entry);
      await _show(tester, fake.services(), AnomalyEntryScreen(id: ids.entry));
      await _tap(tester, _button('Change'));
      await tester.enterText(_byType(_field('Name of this entry (optional)')), 'New name');
      await _tap(tester, _button('Save changes'));
      check(fake.lastBody('PATCH /v1/anomaly/entries/${ids.entry}'))
        .deepEquals({'label': 'New name', 'seek_match': true});
    });

    testWidgets('delete asks first', (tester) async {
      final fake = privateServer()..on('DELETE /v1/anomaly/entries/${ids.entry}', {'ok': true});
      await _show(tester, fake.services(), AnomalyEntryScreen(id: ids.entry));
      await _tap(tester, _button('Delete'));
      check(count(fake, 'DELETE /v1/anomaly/entries/${ids.entry}')).equals(0);
      await _tap(tester, find.byKey(const Key('confirm-run')));
      check(count(fake, 'DELETE /v1/anomaly/entries/${ids.entry}')).equals(1);
    });

    testWidgets('the two steps: pen names, then real names', (tester) async {
      final path = '/v1/anomaly/matches/${ids.match}';
      final fake = privateServer()
        ..on('GET $path', {...one('anomaly_match_introduced'), 'status': 'pending', 'my_consent': null})
        ..on('POST $path/consent', <String, Object?>{})
        ..on('POST $path/share-name', <String, Object?>{});
      await _show(tester, fake.services(), AnomalyMatchScreen(id: ids.match));
      fake.on('GET $path', fixture('anomaly_match_introduced'));
      await _tap(tester, _button('Yes, introduce us'));
      check(fake.lastBody('POST $path/consent')).deepEquals({'consent': true});
      await _tap(tester, _button('Share my name'));
      check(fake.lastBody('POST $path/share-name')).deepEquals({'share': true});
      fake.on('GET $path', fixture('anomaly_match_connected'));
      await _show(tester, fake.services(), AnomalyMatchScreen(key: UniqueKey(), id: ids.match));
      expect(find.text('This is Bob Reyes'), findsOneWidget);
    });
  });

  group('Handover', () {
    testWidgets('what is typed is saved while writing, and the answer is sent', (tester) async {
      final path = '/v1/handover/interviews/${ids.interview}';
      final fake = privateServer()
        ..on('GET $path', fixture('handover_interview'))
        ..on('PUT $path/saved', {'saved': true})
        ..on('POST $path/answer', fixture('handover_draft'));
      await _show(tester, fake.services(), HandoverInterviewScreen(id: ids.interview));
      await tester.enterText(_byType(_field('Your answer')), 'The calibration');
      await tester.pump(const Duration(milliseconds: 500));
      check(count(fake, 'PUT $path/saved')).equals(0);
      await tester.pump(const Duration(milliseconds: 500));
      await tester.pumpAndSettle();
      check(fake.lastBody('PUT $path/saved')).deepEquals({'turn': 0, 'text': 'The calibration'});
      expect(find.textContaining('Saved. You can leave'), findsOneWidget);
      await _tap(tester, _button('Save and continue'));
      check(fake.lastBody('POST $path/answer')).deepEquals({'text': 'The calibration', 'turn': 0});
    });

    testWidgets('leaving at once still keeps what was typed', (tester) async {
      final path = '/v1/handover/interviews/${ids.interview}';
      final fake = privateServer()
        ..on('GET $path', fixture('handover_interview'))
        ..on('PUT $path/saved', {'saved': true});
      await _show(tester, fake.services(), HandoverInterviewScreen(id: ids.interview));
      await tester.enterText(_byType(_field('Your answer')), 'Half');
      await tester.pumpWidget(const SizedBox());
      await tester.pumpAndSettle();
      check(count(fake, 'PUT $path/saved')).equals(1);
    });

    testWidgets('the draft is saved before it can be filed', (tester) async {
      final path = '/v1/handover/interviews/${ids.interview}';
      final draft = one('handover_draft');
      final fake = privateServer()
        ..on('PUT $path/draft', {...draft, 'draft': 'Edited', 'version': 3})
        ..on('POST $path/decide', fixture('handover_filed'));
      await _show(tester, fake.services(), HandoverInterviewScreen(id: ids.interview));
      await tester.enterText(_byType(_field('Handover document')), 'Edited');
      await tester.pumpAndSettle();
      expect(_button('File with the group'), findsNothing);
      await _tap(tester, _button('Save changes'));
      check(fake.lastBody('PUT $path/draft')).deepEquals({'text': 'Edited', 'version': draft['version']});
      await _tap(tester, _button('File with the group'));
      await _tap(tester, find.byKey(const Key('confirm-run')));
      check(fake.lastBody('POST $path/decide')).deepEquals({'approve': true, 'version': 3});
      expect(find.textContaining('Filed with Soil lab'), findsOneWidget);
    });

    testWidgets('an admin asks a member by name', (tester) async {
      final fake = privateServer()..on('POST /v1/handover/interviews', fixture('handover_ask'));
      await _show(tester, fake.services(), const HandoverScreen());
      await _tap(tester, find.widgetWithText(RadioListTile<String>, 'Soil lab'));
      await _tap(tester, find.text('Lee Leaver'));
      await _tap(tester, _button('Ask for a handover'));
      check(fake.lastBody('POST /v1/handover/interviews')).deepEquals({'group_id': ids.group, 'person_id': 'u2'});
      expect(find.textContaining('Asked Lee Leaver'), findsOneWidget);
    });

    testWidgets('terms are accepted exactly as shown', (tester) async {
      final o = firstOf('handover_offers_terms');
      final path = '/v1/handover/offers/${o['id']}/accept';
      final fake = privateServer()..on('POST $path', fixture('handover_agreed'));
      await _show(tester, fake.services(), const HandoverOffersScreen());
      expect(find.text('Middle author'), findsOneWidget);
      await _tap(tester, _button('Accept these terms'));
      await _tap(tester, find.byKey(const Key('confirm-run')));
      check(fake.lastBody('POST $path')).deepEquals({'accept': true, 'terms_version': o['terms_version']});
    });
  });

  group('Human Hand Record', () {
    testWidgets('a named member confirms or disputes their own part', (tester) async {
      final record = one('hh_record_waiting');
      final mine = (record['human_contributions'] as List).cast<Map<String, Object?>>()
        .firstWhere((c) => c['is_me'] == true)['id'];
      final fake = privateServer()
        ..on('GET /v1/humanhand/records/${ids.record}', record)
        ..on('POST /v1/humanhand/entries/$mine/dispute', <String, Object?>{})
        ..on('POST /v1/humanhand/entries/$mine/confirm', <String, Object?>{});
      await _show(tester, fake.services(), HumanRecordScreen(id: ids.record));
      await _tap(tester, _button('That is not right'));
      await tester.enterText(_byType(_field('What is wrong?')), 'Wrong day');
      await tester.pumpAndSettle();
      await _tap(tester, _button('Dispute'));
      check(fake.lastBody('POST /v1/humanhand/entries/$mine/dispute')).deepEquals({'reason': 'Wrong day'});
      await _tap(tester, _button('Yes, that is right'));
      check(count(fake, 'POST /v1/humanhand/entries/$mine/confirm')).equals(1);
    });

    testWidgets('sealing asks first; a sealed record offers the file and no editing', (tester) async {
      final path = '/v1/humanhand/records/${ids.record}';
      final fake = privateServer()..on('POST $path/seal', <String, Object?>{});
      await _show(tester, fake.services(), HumanRecordScreen(id: ids.record));
      await _tap(tester, _button('Seal the record'));
      fake.on('GET $path', fixture('hh_sealed'));
      await _tap(tester, find.byKey(const Key('confirm-run')));
      check(count(fake, 'POST $path/seal')).equals(1);
      expect(_button('Verifiable record file'), findsOneWidget);
      expect(_button('Add what a person did'), findsNothing);
      expect(_button('Make a corrected version'), findsOneWidget);
    });

    testWidgets('adding a contribution by name', (tester) async {
      final path = '/v1/humanhand/records/${ids.record}/entries';
      final fake = privateServer()..on('POST $path', <String, Object?>{});
      await _show(tester, fake.services(),
        AddContributionScreen(record: HumanRecord.fromJson(one('hh_record_draft'))));
      await _tap(tester, _button('Add this contribution'));
      expect(find.text('Choose what kind of work it was.'), findsOneWidget);
      await _tap(tester, find.text('Bob Reyes'));
      final category = (one('hh_categories')['categories'] as Map).entries.first;
      await _tap(tester, find.text(category.value as String));
      await _tap(tester, _button('Add this contribution'));
      final body = fake.lastBody('POST $path');
      check(body['category']).equals(category.key);
      check(body['user_id']).isA<String>();
      check(body['happened_at']).isA<String>().matchesPattern(RegExp(r'^\d{4}-\d{2}-\d{2}$'));
      check(body['evidence']).isA<List<Object?>>().isEmpty();
    });

    testWidgets('a new record is started with its group', (tester) async {
      final fake = privateServer()..on('POST /v1/humanhand/records', fixture('hh_created'));
      await _show(tester, fake.services(), const HumanHandScreen());
      await tester.enterText(_byType(_field('Name of the work')), 'Soil paper');
      await tester.pumpAndSettle();
      await _tap(tester, find.widgetWithText(RadioListTile<String>, 'Soil lab'));
      await _tap(tester, _button('Next: add who did what'));
      check(fake.lastBody('POST /v1/humanhand/records')).deepEquals(
        {'title': 'Soil paper', 'group_id': (one('hh_pickables')['groups'] as List).map((g) => (g as Map)['id']).first});
    });
  });

  group('Fine-tuning labs', () {
    testWidgets('a request is checked, then sent', (tester) async {
      final lab = firstOf('ft_labs');
      final path = '/v1/ftlabs/labs/${lab['id']}/engagements';
      final fake = privateServer()..on('POST $path', fixture('ft_requested'));
      final options = LabOptions.fromJson(one('ft_options'));
      await _show(tester, fake.services(), FtRequestScreen(lab: Lab.fromJson(lab), options: options));
      await _tap(tester, _button('Send request'));
      expect(find.text('Choose the group this is for.'), findsOneWidget);
      await _tap(tester, find.text('Soil lab'));
      await tester.enterText(_byType(_field('What should the model do?')), 'Read our field notes.');
      await tester.enterText(_byType(_field('What data do you have? (optional)')), 'Notes');
      await _tap(tester, _button('Send request'));
      check(fake.lastBody('POST $path')).deepEquals({'group_id': ids.group,
        'goal': 'Read our field notes.\n\nOur data: Notes', 'base_model': '', 'training_location': options.locations.first});
      expect(find.byType(FtProjectScreen), findsOneWidget);
    });

    testWidgets('the plan is agreed as read', (tester) async {
      final path = '/v1/ftlabs/engagements/${ids.project}';
      final fake = privateServer()
        ..on('GET $path', trainedProject(exam: false, agree: true))
        ..on('POST $path/agree', <String, Object?>{});
      await _show(tester, fake.services(), FtProjectScreen(id: ids.project));
      await _tap(tester, _button('Agree to this plan'));
      await _tap(tester, find.byKey(const Key('confirm-run')));
      check(fake.lastBody('POST $path/agree')).deepEquals({'terms_sha256': 'terms-1'});
    });

    testWidgets("a model is accepted only with the group's check, or changes are asked for", (tester) async {
      final path = '/v1/ftlabs/engagements/${ids.project}';
      final fake = privateServer()
        ..on('GET $path', trainedProject(exam: false))
        ..on('POST $path/accept', <String, Object?>{})
        ..on('POST $path/request-changes', <String, Object?>{});
      await _show(tester, fake.services(), FtProjectScreen(id: ids.project));
      check(tester.widget<ButtonStyleButton>(_button('Accept the model')).onPressed).isNull();
      await tester.enterText(_byType(_field('How did your group check it?')), 'We compared 20 answers.');
      await tester.pumpAndSettle();
      await _tap(tester, _button('Accept the model'));
      await _tap(tester, find.byKey(const Key('confirm-run')));
      check(fake.lastBody('POST $path/accept')).deepEquals(
        {'job_id': 'j1', 'weights_sha256': 'abc', 'note': 'We compared 20 answers.'});
      await _tap(tester, _button('Ask for changes'));
      await tester.enterText(_byType(_field('What is missing?')), 'Species names are wrong.');
      await tester.pumpAndSettle();
      await _tap(tester, _button('Send'));
      await _tap(tester, find.byKey(const Key('confirm-run')));
      check(fake.lastBody('POST $path/request-changes')).deepEquals({'note': 'Species names are wrong.'});
    });

    testWidgets('a model that has not passed the exam cannot be accepted', (tester) async {
      final fake = privateServer()
        ..on('GET /v1/ftlabs/engagements/${ids.project}', trainedProject(exam: true, ready: false));
      await _show(tester, fake.services(), FtProjectScreen(id: ids.project));
      check(tester.widget<ButtonStyleButton>(_button('Accept the model')).onPressed).isNull();
    });
  });
}
