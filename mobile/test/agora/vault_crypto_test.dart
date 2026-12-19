import 'dart:convert';
import 'dart:io';

import 'package:checks/checks.dart';
import 'package:test/test.dart';
import 'package:zulip/agora/vault/vault_crypto.dart';

/// Fixtures from the Python reference: test/agora/fixtures/gen_vault_fixtures.py.
Map<String, Object?> fixture() => (jsonDecode(
  File('test/agora/fixtures/vault_v1.json').readAsStringSync()) as Map).cast<String, Object?>();

void main() {
  final f = fixture();
  final det = (f['deterministic'] as Map).cast<String, Object?>();
  final random = (f['random_body'] as Map).cast<String, Object?>();

  test('same public key from the same private seed as Python', () async {
    final me = await VaultIdentity.fromSeed(unb64(f['owner_private_key'] as String));
    check(me.publicKeyB64).equals(f['owner_public_key'] as String);
  });

  test('unwraps and decrypts an entry produced by the Python client', () async {
    final me = await VaultIdentity.fromSeed(unb64(f['owner_private_key'] as String));
    final k = await unwrapKey((random['owner_wrapped_key'] as Map).cast(), me);
    check(b64(k)).equals(f['entry_key'] as String);
    final clear = await decryptEntry(random['ciphertext'] as String, random['nonce'] as String, k);
    check(utf8.decode(clear)).equals(f['plaintext_utf8'] as String);
    check(await sha256Hex(clear)).equals(f['sha256'] as String);
  });

  test('wrap and content encryption are byte-identical to Python for fixed randomness', () async {
    final k = unb64(f['entry_key'] as String);
    final env = await wrapKey(k, f['owner_public_key'] as String,
      ephemeralSeed: unb64(det['ephemeral_private_key'] as String),
      nonce: unb64(det['wrap_nonce'] as String));
    check(env).deepEquals((det['envelope'] as Map).cast<String, Object?>());
    final enc = await encryptEntry(utf8.encode(f['plaintext_utf8'] as String),
      f['owner_public_key'] as String, entryKey: k, nonce: unb64(det['content_nonce'] as String));
    check(enc.body['ciphertext']).equals(det['ciphertext']);
    // New entries never carry the unkeyed hash.
    check(enc.body['sha256']).not((it) => it.equals(f['sha256']));
    check(enc.body['commit_alg']).equals(commitV2);
  });

  // Shared vector with the Python reference and the web client
  // (web/src/lib/vault/__tests__/vectors.json: commit_salt_b64, commitment_v2).
  const vectorText = 'A falsifiable idea: soil fungi route nitrogen to seedlings. \u2713';
  const vectorSalt = 'ICEiIyQlJicoKSorLC0uLzAxMjM0NTY3ODk6Ozw9Pj8=';
  const vectorCommitment = 'd6d2bce4360f32036c0d4d7900895c0b202835492754269ecec1d73985765f5d';

  test('v2 commitment matches the Python and web reference vector', () async {
    check(await commitment(utf8.encode(vectorText), unb64(vectorSalt))).equals(vectorCommitment);
    check(await sha256Hex(utf8.encode(vectorText)))
      .equals('2a36e5f5e6dbab0ad995ad89ebc4e6d4ff5e43808b26bd61def43c9b78ead3da');
    await check(commitment(utf8.encode('x'), [1, 2, 3])).throws<ArgumentError>();
  });

  test('new entries seal a keyed commitment; the salt is only inside encrypted_meta', () async {
    final me = await VaultIdentity.generate();
    final clear = utf8.encode('yes');
    final yesSha = await sha256Hex(clear);
    final enc = await encryptEntry(clear, me.publicKeyB64);
    check(enc.body['commit_alg']).equals(commitV2);
    check(enc.body['sha256']).not((it) => it.equals(yesSha));
    check(jsonEncode(enc.body)).not((it) => it.contains('commit_salt'));
    final meta = await decryptMeta(enc.body['encrypted_meta'], enc.entryKey);
    check(meta!.keys).deepEquals(['commit_salt']); // no title given: none stored
    final salt = commitSaltOf(meta)!;
    check(salt.length).equals(32);
    check(await verifyCommitment(enc.body['sha256'] as String, clear, salt)).isTrue();
    check(await verifyCommitment((enc.body['sha256'] as String).toUpperCase(), clear, salt)).isTrue();
    check(await verifyCommitment(enc.body['sha256'] as String, utf8.encode('no'), salt)).isFalse();
    check(await verifyCommitment(enc.body['sha256'] as String, clear, List.filled(32, 0))).isFalse();
    check(await verifyCommitment(enc.body['sha256'] as String, clear, salt.sublist(0, 16))).isFalse();
    check(await verifyCommitment(enc.body['sha256'] as String, clear, null)).isFalse();
    check(await verifyCommitment(enc.body['sha256'] as String, clear, salt, alg: 'md5')).isFalse();
    // Two entries with the same content give unrelated commitments.
    final again = await encryptEntry(clear, me.publicKeyB64);
    check(again.body['sha256']).not((it) => it.equals(enc.body['sha256']));
  });

  test('entries from older app versions (unkeyed hash) still verify, as legacy', () async {
    final clear = utf8.encode(f['plaintext_utf8'] as String);
    check(await verifyCommitment(f['sha256'] as String, clear, null, alg: commitLegacy)).isTrue();
    check(await verifyCommitment(f['sha256'] as String, utf8.encode('other'), null, alg: commitLegacy)).isFalse();
    check(commitSaltOf({'title': 't'})).isNull();
    check(commitSaltOf({'commit_salt': '***'})).isNull();
    check(commitSaltOf(null)).isNull();
  });

  test('round trip with a fresh identity, share to another user, encrypted title', () async {
    final alice = await VaultIdentity.generate();
    final bob = await VaultIdentity.generate();
    final enc = await encryptEntry(utf8.encode('secret idea'), alice.publicKeyB64, title: 'Working title');
    final k = await unwrapKey((enc.body['owner_wrapped_key'] as Map).cast(), alice);
    final meta = (await decryptMeta(enc.body['encrypted_meta'], k))!;
    check(meta['title']).equals('Working title');
    check(commitSaltOf(meta)).isNotNull();
    final toBob = await wrapKey(k, bob.publicKeyB64);
    final kb = await unwrapKey(toBob, bob);
    check(utf8.decode(await decryptEntry(enc.body['ciphertext'] as String, enc.body['nonce'] as String, kb)))
      .equals('secret idea');
    // Alice cannot open Bob's envelope (AAD binds the recipient key).
    await check(unwrapKey(toBob, alice)).throws<Object>();
  });

  test('tampered ciphertext fails', () async {
    final me = await VaultIdentity.fromSeed(unb64(f['owner_private_key'] as String));
    final k = await unwrapKey((random['owner_wrapped_key'] as Map).cast(), me);
    final ct = unb64(random['ciphertext'] as String)..[0] ^= 1;
    await check(decryptEntry(b64(ct), random['nonce'] as String, k)).throws<Object>();
  });
}
