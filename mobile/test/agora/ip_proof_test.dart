import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:zulip/agora/api/json_http.dart';
import 'package:zulip/agora/ip/proof.dart';

/// Byte for byte with the services and the web:
/// - seal_vectors_v1.json was written by services/agora/modules/seal (`salted_commitment`);
/// - seal_proofs_v1.json is web/src/lib/evidence/__tests__/proofs.json (proof files written by the services' routes),
///   which services/agora/modules/seal/verify.py accepts.
Json _read(String name) => obj(jsonDecode(File('test/agora/fixtures/$name').readAsStringSync()));

const _text = 'soil core protocol\n';

/// The same bytes the generator made.
Uint8List _big(int n) => Uint8List.fromList(List.generate(n, (i) => (i * 31 + 7) % 251));

void main() {
  test('fingerprints and blinded values match the server, also for a large file read in pieces', () async {
    final vectors = objList(_read('seal_vectors_v1.json')['vectors']);
    check(vectors).length.equals(4);
    for (final v in vectors) {
      final data = v['text'] != null ? Uint8List.fromList(utf8.encode(str(v['text']))) : _big(integer(v['size']));
      check(data.length).equals(integer(v['size']));
      Stream<List<int>> pieces() async* {
        for (var i = 0; i < data.length; i += 65537) {
          yield Uint8List.sublistView(data, i, i + 65537 > data.length ? data.length : i + 65537);
        }
      }
      var last = 0;
      final sum = await sha256OfStream(pieces(), onBytes: (n) => last = n);
      check(sum).equals(str(v['sha256']));
      check(last).equals(data.length);
      if (v['text'] != null) check(textSha256(str(v['text']))).equals(str(v['sha256']));
      check(blind(sum, str(v['salt']))).equals(str(v['blinded']));
    }
  });

  test('a fresh secret code is 32 bytes of hex and differs every time', () {
    final a = newCode(), b = newCode();
    check(isHex64(a)).isTrue();
    check(a).not((it) => it.equals(b));
  });

  final real = _read('seal_proofs_v1.json');
  final keys = [for (final k in objList(obj(real['keys'])['keys'])) str(k['public_key'])];
  Json plain() => obj(jsonDecode(jsonEncode(real['plain'])));
  Json blinded() => obj(jsonDecode(jsonEncode(real['blinded'])));
  final file = textSha256(_text);

  Future<Map<String, CheckState>> states(Json p, {String? sha, List<String>? k, String code = ''}) async =>
    {for (final c in (await checkProof(ProofFile(p), sha ?? file, k ?? keys, code)).checks) c.id: c.state};

  test('accepts the sealed file and nothing else', () async {
    for (final p in [plain(), blinded()]) {
      check((await checkProof(ProofFile(p), file, keys)).verdict).equals(CheckState.ok);
      check((await checkProof(ProofFile(p), textSha256('$_text '), keys)).verdict).equals(CheckState.bad);
    }
  });

  test('finds a changed time, seal, link or signature', () async {
    const at = '2020-01-01T00:00:00+00:00';
    check((await states(plain()..['sealed_at'] = at))['entry']).equals(CheckState.bad);
    final moved = plain()..['sealed_at'] = at;
    obj((moved['proofs'] as List).first)['data'] = {...obj(obj((moved['proofs'] as List).first)['data']), 'at': at};
    final s = await states(plain()..['sealed_at'] = at..['proofs'] = [{'method': 'local_chain',
      'data': {...obj(objList(plain()['proofs']).first['data']), 'at': at}}]);
    check(s['entry']).equals(CheckState.bad);
    check(s['signature']).equals(CheckState.bad);
    check((await states(plain()..['sha256'] = 'a' * 64))['file']).equals(CheckState.bad);
    check((await states(plain()..['proofs'] = <Object?>[]))['entry']).equals(CheckState.bad);
    final sig = obj(plain()['signature']);
    check((await states(plain()..['signature'] = {...sig, 'signature': '00' * 64}))['signature']).equals(CheckState.bad);
    check((await states(plain()..['signature'] = {'public_key': 'zz', 'signature': '1'}))['signature']).equals(CheckState.bad);
  });

  test("never calls a file signed by Agora without knowing Agora's key", () async {
    check((await checkProof(ProofFile(plain()), file, ['b' * 64])).verdict).equals(CheckState.bad);
    check((await checkProof(ProofFile(plain()), file, null)).verdict).equals(CheckState.unknown);
    check((await checkProof(ProofFile(plain()..['signature'] = null), file, keys)).verdict).equals(CheckState.unknown);
  });

  test('a private seal needs its secret code', () async {
    final code = str(obj(blinded()['blinding'])['salt']);
    Json without() => blinded()..['blinding'] = {...obj(blinded()['blinding']), 'salt': null};
    check((await states(without()))['file']).equals(CheckState.unknown);
    check((await states(without(), code: code))['file']).equals(CheckState.ok);
    check((await states(without(), code: newCode()))['file']).equals(CheckState.bad);
    check(blind(file, code)).equals(str(blinded()['sha256']));
  });

  test('a test timestamp is worth nothing', () async {
    final p = plain()..['sandbox'] = true;
    final r = await checkProof(ProofFile(p), file, keys);
    check(r.checks.last.text).contains('test and proves nothing');
  });

  test('reads the proof inside a record or timeline download, and refuses other files', () async {
    check(readProofs(jsonEncode(real['record']))).length.equals(1);
    final many = readProofs(jsonEncode({'proof': plain()..['sha256'] = 'a' * 64,
      'earlier_proofs': [{'version': 1, 'proof': plain()}, null]}));
    check(many).length.equals(2);
    check((await checkProofs(many, file, keys)).verdict).equals(CheckState.ok);
    check(readProofs(jsonEncode({'proofs': {'a': plain(), 'b': blinded()}}))).length.equals(2);
    for (final t in ['', 'hello', 'null', '[]', '{}', '{"proofs":[]}']) {
      check(() => readProofs(t)).throws<FormatException>();
    }
  });

  test('size and file names', () {
    check(sizeLabel(1500)).equals('1.5 kB');
    check(sizeLabel(12)).equals('12 bytes');
    check(fileName('Soil: core / protocol!', '-proof.json')).equals('Soil-core-protocol-proof.json');
    check(fileName('  ', '.bin')).equals('agora.bin');
  });
}
