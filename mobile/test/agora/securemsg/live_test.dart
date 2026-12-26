/// The phone's code against a running Agora server, so the routes, the server's own checks of keys, proofs and messages,
/// and this client are known to fit. Skipped unless AGORA_SECUREMSG_LIVE names a throwaway development server whose
/// members u_ada, u_bea and u_cem are connected and have no devices yet.
library;

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:zulip/agora/api/json_http.dart';
import 'package:zulip/agora/auth/token_provider.dart';
import 'package:zulip/agora/auth/token_store.dart';
import 'package:zulip/agora/securemsg/backup.dart';
import 'package:zulip/agora/securemsg/base.dart';
import 'package:zulip/agora/securemsg/client.dart';
import 'package:zulip/agora/securemsg/session.dart';
import 'package:zulip/agora/securemsg/trust.dart';

void main() {
  final base = Platform.environment['AGORA_SECUREMSG_LIVE'];
  final dirs = <Directory>[];
  SecureMessages phone(String user) {
    final dir = Directory.systemTemp.createTempSync('agora-securemsg-live');
    dirs.add(dir);
    return SecureMessages(JsonHttp(baseUrl: Uri.parse(base!), tokens: DevTokenProvider('dev:$user')), MemoryTokenStore(), folder: () async => dir);
  }
  tearDownAll(() {
    for (final d in dirs) {
      if (d.existsSync()) d.deleteSync(recursive: true);
    }
  });
  Future<List<String>> texts(SecureDevice d, String thread) async => [for (final m in (await d.messages(thread)).items) m.body];
  Matcher refusal(String code) => throwsA(isA<SecureError>().having((e) => e.code, 'code', code));

  test('devices, messages, a group, approval, backup, recovery, report', skip: base == null, timeout: const Timeout(Duration(minutes: 5)), () async {
    final long = List.filled(300, 'grüße ✓').join(' ');
    final adaPhone = phone('u_ada');
    expect((await adaPhone.api.config()).suites, contains('openpgp'));
    final ada = await adaPhone.create('u_ada', 'Phone'), bea = await phone('u_bea').create('u_bea', 'Phone');
    final people = (await ada.people('')).people;
    expect({for (final p in people) p.userId: p.hasDevice}, {'u_bea': true, 'u_cem': false});
    final toBea = (await ada.openDirect('u_bea', people.firstWhere((p) => p.userId == 'u_bea').name)).thread;
    expect((await ada.send(toBea, long)).status, 'sent');
    expect((await bea.sync()).received, 1);
    expect(await texts(bea, 'd:u_ada'), [long]);
    await bea.send('d:u_ada', 'for an hour', ttl: 3600);
    await ada.sync();
    expect((await ada.messages(toBea)).items.last.expiresAt, isNotNull);
    await ada.verify('u_bea', [for (final p in ada.contact('u_bea').devices) p.fpr]);
    expect(ada.contact('u_bea').status, ContactStatus.verified);

    // A second device of Bea: nothing until she approves it; then Ada sees that Bea approved it.
    final bea2 = await phone('u_bea').create('u_bea', 'Tablet');
    expect(bea2.state.deviceState, 'pending');
    await expectLater(bea2.sync(), refusal('device_pending'));
    await bea.approve((await bea.myDevices()).firstWhere((r) => r.trust == DeviceTrust.pending).device);
    await bea2.myDevices();
    expect(bea2.state.deviceState, 'active');
    await bea2.acceptOwnDevice(bea.state.fpr);
    await expectLater(ada.send(toBea, 'wait'), refusal('keys_changed'));
    final c = ada.contact('u_bea');
    expect((c.fresh.single.endorsed, c.status), (true, ContactStatus.changed));
    await ada.accept('u_bea', [c.fresh.single.fpr], compared: true);
    await ada.send(toBea, 'to both');
    expect(((await bea.sync()).received, (await bea2.sync()).received), (1, 1));

    // A group. Whoever has not joined gets nothing.
    final cem = await phone('u_cem').create('u_cem', 'Phone');
    final g = await ada.startGroup(['u_bea', 'u_cem'], 'Field team');
    await bea.joinGroup((await bea.invitations()).single);
    await cem.joinGroup((await cem.invitations()).single);
    await ada.send(g.thread, 'hello all');
    await bea.sync();
    expect((await cem.sync()).received, 1);
    expect((await texts(cem, g.thread), cem.title(cem.conversation(g.thread)!)).toString(), '([hello all], Field team)');
    await ada.changeMember(g.thread, 'remove', 'u_cem');
    await cem.sync();
    expect(cem.conversation(g.thread)!.left, isTrue);

    await bea.report('u_ada', 'spam', 'a test', [(await bea.messages('d:u_ada')).items.last]);

    // The backup on another phone is the same device again.
    final file = await ada.backup('correct horse battery staple');
    final r = await phone('u_ada').restore('u_ada', 'New phone', await openBackup(file, 'correct horse battery staple', 'u_ada'));
    expect((r.newKey, r.device.state.deviceId, (await texts(r.device, toBea)).last), (false, ada.state.deviceId, 'to both'));

    // Starting over waits; the devices still there can remove the newcomer.
    final lost = await phone('u_ada').create('u_ada', 'Lost everything');
    expect((await lost.recover()).recoveryReadyAt!.isAfter(DateTime.now()), isTrue);
    await expectLater(lost.finishRecovery(), refusal('recovery_wait'));
    await ada.revoke(lost.state.deviceId);
    await expectLater(lost.sync(), refusal('device_removed'));
    expect(lost.state.deviceState, 'removed');
  });
}
