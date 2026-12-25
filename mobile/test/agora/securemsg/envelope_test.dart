/// The message format, against the vectors the server and the web client use, and backup passphrases.
library;

import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:zulip/agora/api/json_http.dart' show Json, integer, obj, objList, str;
import 'package:zulip/agora/securemsg/base.dart';
import 'package:zulip/agora/securemsg/envelope.dart';
import 'package:zulip/agora/securemsg/kdf.dart';

void main() {
  // A copy would drift: this is the server's own file, when the whole repository is checked out.
  final v = obj(jsonDecode(File('../services/tests/securemsg/agora-pgp-v2.json').readAsStringSync()));

  Envelope from(Object? json) {
    final e = obj(json);
    final p = problem(e);
    if (p != null) throw BadMessage(p);
    return Envelope.decode(padBytes(utf8Bytes(canonicalText(e))));
  }

  test('valid messages: written byte for byte as elsewhere, and read again', () {
    final all = objList(v['valid']);
    expect(all, isNotEmpty);
    for (final x in all) {
      final env = from(x['envelope']), raw = env.encode();
      expect(env.toJson(), x['envelope'], reason: str(x['name']));
      expect(sha256Hex(utf8Bytes(canonicalText(env.toJson()))), x['canonical_sha256'], reason: str(x['name']));
      expect((raw.length, sha256Hex(raw)), (x['padded_length'], x['padded_sha256']), reason: str(x['name']));
    }
  });
  test('everything else is refused', () {
    final all = objList(v['bad_plaintext']);
    expect(all, isNotEmpty);
    for (final x in all) {
      expect(() => Envelope.decode(b64d(x['base64'])), throwsA(isA<BadMessage>()), reason: str(x['name']));
    }
  });
  test('a valid message in the wrong place is refused for the right reason', () {
    final all = objList(v['received']);
    expect(all, isNotEmpty);
    for (final x in all) {
      final c = {...obj(v['received_context']), ...obj(x['context'])}, h = obj(c['header']), me = obj(c['me']);
      final got = checkReceived(from(x['envelope']), conv: str(h['conv']), msg: str(h['msg']), senderUser: str(c['sender_user_id']),
        senderDevice: str(c['sender_device_id']), pinnedFpr: str(c['pinned_fpr']),
        me: (user: str(me['user']), device: str(me['device']), fpr: str(me['fpr'])), now: integer(c['now']));
      // Replays and the conversation are judged where the phone's memory is: receive.dart (logic_test.dart).
      final elsewhere = const ['replay', 'conversation'].contains(x['expect']);
      expect(got, elsewhere ? anyOf(isNull, x['expect']) : x['expect'], reason: str(x['name']));
    }
  });
  test('no single changed byte is read as a message with the same meaning', () {
    final raw = from(objList(v['valid']).first['envelope']).encode();
    final was = jsonEncode(Envelope.decode(raw).toJson());
    for (var i = 0; i < raw.length; i++) {
      final x = Uint8List.fromList(raw)..[i] ^= 1;
      try {
        expect(jsonEncode(Envelope.decode(x).toJson()), isNot(was));
      } on BadMessage { /* expected */ }
    }
  });

  test('canonical text matches the server: sorted keys, no spaces, no escapes beyond the needed ones', () {
    expect(canonicalText({'b': [1, null, true], 'a': {'z': 'é"\\\n\u0001\u{1F600}/', 'é': 1, 'y': 2}}),
      '{"a":{"y":2,"z":"é\\"\\\\\\n\\u0001\u{1F600}/","é":1},"b":[1,null,true]}');
  });

  test('passphrases are rated and suggested', () {
    expect([for (final p in ['short', 'aaaaaaaaaaaaaaa', 'password12345', 'correct horse battery', 'correct horse battery staple cat',
      'oops, the soil sample dried out']) strengthOf(p)],
      [Strength.short, Strength.weak, Strength.weak, Strength.fair, Strength.strong, Strength.strong]);
    expect(suggestPassphrase(), matches(RegExp(r'^([a-hjkmnp-z2-9]{4}-){5}[a-hjkmnp-z2-9]{4}$')));
    expect(strengthOf(suggestPassphrase()), Strength.strong);
  });
  test('a file cannot ask for endless or no work', () {
    final Json k = newKdf(kdfCost);
    expect(kdfOk(k), isTrue);
    for (final bad in [{'m': 8000000}, {'m': 1}, {'t': 0}, {'t': 1.5}, {'p': 9}, {'salt': 'x'}, {'name': 'none'}]) {
      expect(kdfOk({...k, ...bad}), isFalse, reason: '$bad');
    }
  });
}
