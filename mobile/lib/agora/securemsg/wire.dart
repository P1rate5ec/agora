/// One envelope to and from what travels.
library;

import '../api/json_http.dart' show Json, obj, str;
import 'base.dart';
import 'envelope.dart';
import 'models.dart';
import 'openpgp/keys.dart' show OwnKey;
import 'openpgp/message.dart';

/// The body of `POST /v1/securemsg/messages`.
Future<Json> encryptEnvelope(VaultState s, OwnKey me, Envelope env, List<Pin> targets) async => {
  'mode': suiteOpenPgp,
  'header': {'v': 2, 'suite': suiteOpenPgp, 'conv': env.conv, 'msg': env.msg},
  'nonce': '',
  'ciphertext': await sealTo(env.encode(), [for (final t in targets) t.openpgpKey!], me),
  'sender_device_id': s.deviceId,
  'deliveries': [for (final t in targets) {'device_id': t.deviceId}],
  if (env.expiresAt != null) 'expires_in_seconds': ((env.expiresAt! - env.sent) / 1000).round(),
};

/// Decrypts with this phone's key, checks the signature with the pinned key only, then checks what was signed.
/// Throws when it is not a valid message at all; otherwise says why it must not be shown, if so.
Future<(Envelope, String?)> openItem(VaultState s, OwnKey me, Json item, Pin pin, int now) async {
  final header = obj(item['header']);
  if (item['mode'] != suiteOpenPgp || header['suite'] != suiteOpenPgp || header['v'] != 2) throw const BadMessage('kind');
  final env = Envelope.decode(await openFrom(str(item['ciphertext']), pin.openpgpKey!, me));
  return (env, checkReceived(env, conv: str(header['conv']), msg: str(header['msg']), senderUser: str(item['sender_user_id']),
    senderDevice: str(obj(item['sender_device'])['device_id']), pinnedFpr: pin.fpr,
    me: (user: s.userId, device: s.deviceId, fpr: s.fpr), now: now));
}
