import 'dart:convert';
import 'dart:io';

import 'package:checks/checks.dart';
import 'package:test/test.dart';
import 'package:zulip/agora/api/json_http.dart' show Json, obj, objList;
import 'package:zulip/agora/vault/vault_api.dart';
import 'package:zulip/agora/vault/vault_content.dart';
import 'package:zulip/agora/vault/vault_crypto.dart';
import 'package:zulip/agora/vault/vault_fingerprint.dart';
import 'package:zulip/agora/vault/vault_key_file.dart';
import 'package:zulip/agora/vault/vault_problem.dart';
import 'package:zulip/agora/vault/vault_recovery.dart';

/// The phone against data the web client's own code made (fixtures/vault_web.json), and the other way round
/// (fixtures/vault_phone.json, which fixtures/vault_web_interop.test.ts opens with the web client's code).
Json fixture(String name) => obj(jsonDecode(File('test/agora/fixtures/$name').readAsStringSync()));
Json recoveryVectors() =>
  obj(jsonDecode(File('../web/src/lib/crypto/__tests__/recovery-vectors.json').readAsStringSync()));

final _people = fixture('vault_people.json');
Future<VaultIdentity> person(String name) =>
  VaultIdentity.fromSeed(unb64(obj(_people[name])['private_key'] as String));

List<int> unhex(String h) => [for (var i = 0; i < h.length; i += 2) int.parse(h.substring(i, i + 2), radix: 16)];
List<int> detRand(int n) => [for (var i = 0; i < n; i++) (7 * i + 3) % 256];
VaultEntry entryOf(Object? body) => VaultEntry.fromJson(obj(body));
Matcher problem(String words) => throwsA(isA<VaultProblem>().having((e) => e.message, 'message', contains(words)));

void main() {
  final w = fixture('vault_web.json');
  final note = obj(w['note']), file = obj(w['file']), rec = obj(w['recovery']);
  final noteBody = obj(note['body']), fileBody = obj(file['body']);
  final noteText = note['text'] as String;

  group('made on the web', () {
    test('a note opens, its title and seal are right, and a changed seal is noticed', () async {
      final ada = await person('ada');
      final e = entryOf(noteBody);
      final key = await unwrapKey(e.ownerWrappedKey!, ada);
      check(b64(key)).equals(note['key'] as String);
      final c = await openContent(e, key);
      check(contentText(c)).equals(noteText);
      check(c.meta.title).equals(note['title'] as String);
      check(c.meta.file).isNull();
      check(c.matchesSeal).isTrue();
      check((await openContent(entryOf({...noteBody, 'sha256': '0' * 64}), key)).matchesSeal).isFalse();
      check((await openContent(entryOf({...noteBody, 'commit_alg': 'sha256'}), key)).matchesSeal).isFalse();
      // A share locked to another person opens for them only.
      check(b64(await unwrapKey(obj(note['for_bob']), await person('bob')))).equals(note['key'] as String);
      await check(unwrapKey(obj(note['for_bob']), ada)).throws<Object>();
      await expectLater(unwrapKey({...e.ownerWrappedKey!, 'v': 2}, ada), problem('newer version'));
    });

    test('a file opens byte for byte', () async {
      final e = entryOf(fileBody);
      final c = await openContent(e, await unwrapKey(e.ownerWrappedKey!, await person('ada')));
      check(b64(c.bytes)).equals(file['bytes'] as String);
      check((c.meta.file!.name, c.meta.file!.type, c.meta.file!.size)).equals(('run 7.bin', 'application/octet-stream', 2000));
      check(c.matchesSeal).isTrue();
    });

    test('the phone writes the same bytes from the same keys, salt and nonces', () async {
      for (final (made, clear, title) in [(note, utf8.encode(noteText), note['title']),
          (file, unb64(file['bytes'] as String), 'Run 7')]) {
        final body = obj(made['body']);
        final details = obj(jsonDecode(made['meta_plaintext'] as String));
        final again = await encryptEntry(clear, (await person('ada')).publicKeyB64, kind: body['kind'] as String,
          title: title as String, meta: details['file'] == null ? null : {'file': VaultFileInfo(
            name: 'run 7.bin', type: 'application/octet-stream', size: clear.length).toJson()},
          entryKey: unb64(made['key'] as String), nonce: unb64(body['nonce'] as String),
          commitSalt: unb64(details['commit_salt'] as String),
          metaNonce: unb64(obj(body['encrypted_meta'])['nonce'] as String));
        check({...again.body}..remove('owner_wrapped_key')).deepEquals({...body}..remove('owner_wrapped_key'));
      }
    });

    test('a key backup file opens with its passphrase only', () async {
      final f = obj(w['key_file']);
      final parsed = parseKeyFile(f['text'] as String);
      final id = await openKeyFile(parsed, f['passphrase'] as String);
      check(b64(id.seed)).equals(b64((await person('ada')).seed));
      await expectLater(openKeyFile(parsed, 'wrong horse'), problem('Wrong passphrase'));
      final bob = (await person('bob')).publicKeyB64;
      await expectLater(openKeyFile({...parsed, 'public_key': bob}, f['passphrase'] as String), problem('damaged'));
      for (final bad in ['', '[]', '{}', 'null', jsonEncode({...parsed, 'iterations': 1e12}), jsonEncode({...parsed, 'ct': ''})]) {
        expect(() => parseKeyFile(bad), problem('not a vault key backup'));
      }
    });

    test('proof files are the same text, and check out', () async {
      final p = obj(w['proof']);
      final salt = commitSaltOf(obj(jsonDecode(note['meta_plaintext'] as String)));
      final text = p['text'] as String;
      check(makeProof(sha256: noteBody['sha256'] as String, commitAlg: commitV2, salt: salt, seal: obj(p['seal']))).equals(text);
      final ok = await checkProof(text, utf8.encode(noteText));
      check((ok.content, ok.stamp, ok.outside)).equals((true, true, false));
      check(ok.at).equals(DateTime.utc(2026, 12, 1, 10));
      check((await checkProof(text, utf8.encode('$noteText '))).content).isFalse();
      final moved = await checkProof(text.replaceAll('2026-12-01', '2020-01-01'), utf8.encode(noteText));
      check((moved.content, moved.stamp, moved.at)).equals((true, false, null));
      await expectLater(checkProof('{}', const []), problem('not a vault proof'));
      await expectLater(checkProof('nope', const []), problem('not a proof'));
    });

    test('recovery: backup, split, pieces from contacts, safety code', () async {
      final key = await parseRecoveryKey(rec['key'] as String);
      check([for (final s in splitSecret(key, 4, 3, rand: detRand)) b64(s)]).deepEquals((rec['split_4_3'] as List).cast());
      final backup = StoredBackup.fromJson(obj(rec['backup']));
      final ada = await person('ada');
      check((await decryptBackup(key, ['u_x', 'u_ada'], backup)).publicKeyB64).equals(ada.publicKeyB64);
      await expectLater(decryptBackup(key, ['u_x'], backup), problem('could not be opened'));
      await expectLater(decryptBackup([...key]..[0] ^= 1, ['u_ada'], backup), problem('does not match'));
      check(await encryptBackup(key, 'u_ada', ada, created: rec['created'] as String, nonce: unb64(backup.nonce)))
        .deepEquals(obj(rec['backup']));
      final temp = await person('temp');
      final pieces = [for (final e in rec['rewrapped'] as List) obj(e)];
      check(await combineShares(pieces, temp, {'u_ada'}, backup.keyCheck)).deepEquals(key);
      await expectLater(combineShares(pieces.sublist(1), temp, {'u_ada'}, backup.keyCheck), problem('not enough'));
      await expectLater(combineShares(pieces, temp, {'u_bob'}, backup.keyCheck), problem('not enough'));
      check(await safetyCode(temp.publicKeyB64)).equals(rec['safety_code'] as String);
      // Contact side: my piece, only for the person who gave it to me.
      final mine = obj(objList(rec['shares'])[1]['envelope']);
      final cy = await person('cy');
      await expectLater(rewrapShare(mine, [cy], temp.publicKeyB64, 'u_mallory'), problem('someone else'));
      await expectLater(rewrapShare(mine, [ada], temp.publicKeyB64, 'u_ada'), problem('not on this phone'));
      final sent = await rewrapShare(mine, [ada, cy], temp.publicKeyB64, 'u_ada');
      check(await combineShares([sent, pieces[0]], temp, {'u_ada'}, backup.keyCheck)).deepEquals(key);
      // One false piece cannot block the honest ones.
      final false_ = await wrapKey(utf8.encode(jsonEncode({'v': 1, 'owner_id': 'u_ada', 'x': 9, 't': 5, 'y': b64(List.filled(32, 1)),
        'key_check': backup.keyCheck})), temp.publicKeyB64);
      check(await combineShares([false_, sent, pieces[0]], temp, {'u_ada'}, backup.keyCheck)).deepEquals(key);
    });
  });

  test('recovery vectors shared with the Python reference', () async {
    final v = recoveryVectors();
    final key = unhex(v['key_hex'] as String);
    final text = v['key_text'] as String;
    check(await formatRecoveryKey(key)).equals(text);
    check(await parseRecoveryKey(text.toLowerCase().replaceAll('-', ' ').replaceAll('0', 'o'))).deepEquals(key);
    await expectLater(parseRecoveryKey('${text[0] == '1' ? '2' : '1'}${text.substring(1)}'), problem('recovery key'));
    await expectLater(parseRecoveryKey('ABCD'), problem('does not look like'));
    check(await keyCheck(key)).equals(v['key_check'] as String);
    final shares = [for (final s in v['shares_hex'] as List) unhex(s as String)];
    check(splitSecret(key, 5, 3, rand: detRand)).deepEquals(shares);
    check(combineSecret(shares.sublist(2))).deepEquals(key);
    check(combineSecret(shares.sublist(0, 2))).not((it) => it.deepEquals(key));
    check(() => combineSecret([shares[0], shares[0]])).throws<ArgumentError>();
    final contact = await VaultIdentity.fromSeed(unb64(v['contact_private_raw_b64'] as String));
    final piece = await unwrapKey(obj(v['share_envelope']), contact);
    check(utf8.decode(piece)).equals(v['share_payload_utf8'] as String);
    check(readSharePiece(piece).share).deepEquals(shares[0]);
    check([for (final n in [3, 4, 5]) defaultThreshold(n)]).deepEquals([2, 3, 3]);
    for (var a = 1; a < 256; a++) {
      check(gfMul(a, gfInv(a))).equals(1);
    }
  });

  test('details from others are not trusted; only safe types are shown', () {
    check(safeFileName('../../etc/pass\u202egnp.exe')).equals('etcpassgnp.exe');
    check(safeFileName('...')).equals('file');
    final m = readMeta({'title': 3, 'file': {'name': 4}, 'commit_salt': '%%'});
    check((m.title, m.file, m.salt)).equals(('', null, null));
    check(readMeta({'title': 'a\ud800'}).title).equals('a\ufffd');
    VaultPreview f(String name, String type, [List<int> b = const [97]]) =>
      previewOf(VaultFileInfo(name: name, type: type), unb64(b64(b)));
    check(f('a.png', 'image/png')).equals(VaultPreview.picture);
    check(f('a.svg', 'image/svg+xml')).equals(VaultPreview.none);
    check(f('a.pdf', 'application/pdf')).equals(VaultPreview.none);
    check(f('a.csv', '')).equals(VaultPreview.text);
    check(f('a.txt', 'text/plain', [255, 254, 0])).equals(VaultPreview.none);
    check(formatSize(749800)).equals('750 KB');
    check(markCode('wm_0123456789abcdef')).equals('89ABCDEF');
    check(saveName(const VaultMeta(title: 'A/B: é?'))).equals('AB é.txt');
    check(signInIdOf('a.${base64Url.encode(utf8.encode('{"sub":"kc-1"}'))}.b')).equals('kc-1');
    check(signInIdOf('dev:alice')).isNull();
  });

  test('a public key everyone could compute with is refused', () async {
    await check(wrapKey(List.filled(32, 1), b64(List.filled(32, 0)))).throws<FormatException>();
  });

  /// Everything the phone makes, for the web to open. VAULT_PHONE_OUT=1 writes the fixture anew.
  test('a phone key file, entry, proof and recovery set round-trip', () async {
    final (ada, bob, temp) = (await person('ada'), await person('bob'), await person('temp'));
    final key = await parseRecoveryKey(rec['key'] as String);
    final n = await encryptEntry(utf8.encode(noteText), ada.publicKeyB64, title: note['title'] as String);
    final d = await encryptEntry(unb64(file['bytes'] as String), ada.publicKeyB64, kind: 'file', title: 'Run 7',
      meta: {'file': const VaultFileInfo(name: 'run 7.bin', type: 'application/octet-stream', size: 2000).toJson()});
    final salt = commitSaltOf(await decryptMeta(n.body['encrypted_meta'], n.entryKey));
    final sealed = n.body['sha256'] as String;
    final chain = {'seq': 8, 'prev_hash': 'a' * 64, 'sha256': sealed, 'seal_id': 'seal_2', 'at': '2026-12-02T10:00:00+00:00'};
    final line = 'agora-seal-chain/v1|8|${'a' * 64}|$sealed|seal_2|2026-12-02T10:00:00+00:00';
    final proof = makeProof(sha256: sealed, commitAlg: commitV2, salt: salt, seal: {'proofs': [
      {'method': 'local_chain', 'status': 'complete', 'data': {...chain, 'entry_hash': await sha256Hex(utf8.encode(line))}}]});
    check((await checkProof(proof, utf8.encode(noteText))).stamp).isTrue();
    final shares = await makeShareEnvelopes(key, 'u_ada', 2,
      [for (final p in ['bob', 'cy', 'di']) ('u_$p', (await person(p)).publicKeyB64)]);
    const pass = 'staple hörse';
    final keyFile = await makeKeyFile(ada, pass, iterations: 2000);
    check((await openKeyFile(parseKeyFile(keyFile), pass)).publicKeyB64).equals(ada.publicKeyB64);
    await expectLater(makeKeyFile(ada, 'short'), problem('at least 8'));
    if (Platform.environment['VAULT_PHONE_OUT'] == null) return;
    File('test/agora/fixtures/vault_phone.json').writeAsStringSync('${const JsonEncoder.withIndent(' ').convert({
      'note': {'body': n.body, 'for_bob': await wrapKey(n.entryKey, bob.publicKeyB64)}, 'file': {'body': d.body},
      'key_file': {'passphrase': pass, 'text': keyFile}, 'proof': {'text': proof},
      'recovery': {'key': rec['key'], 'backup': await encryptBackup(key, 'u_ada', ada), 'shares': shares,
        'rewrapped': [await rewrapShare(obj(shares[0]['envelope']), [bob], temp.publicKeyB64, 'u_ada')]},
    })}\n');
  });

  test('large content goes through the background worker', () async {
    final ada = await person('ada');
    final big = List<int>.filled(300000, 42);
    final enc = await encryptEntry(big, ada.publicKeyB64);
    final c = await openContent(entryOf(enc.body), enc.entryKey);
    check((c.bytes.length, c.matchesSeal)).equals((big.length, true));
  });

  test('fingerprint is the one the web shows', () {
    check(formatFingerprint(vaultFingerprint('3p8bXbLCQqQfE5zBQnqWJdB3KqC8Z3d8Fh3n5r0uVnE='), groups: 4)).equals('2d91 5ae6 bf49 74da');
  });
}
