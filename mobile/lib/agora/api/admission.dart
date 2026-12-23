import 'agora_models.dart' show TermsState, birthDateString;
import 'json_http.dart';

/// What someone new meets now (services/agora/modules/account/admission.py).
enum DoorState { open, inviteOnly, paused, full }

DoorState doorState(Object? v) => switch (v) {
  'invite_only' => DoorState.inviteOnly,
  'paused' => DoorState.paused,
  'full' => DoorState.full,
  _ => DoorState.open, // an older server without an admission state: the age check alone decides
};

/// The `admission` and `terms` parts of `GET /v1/account/me`.
class DoorStatus {
  const DoorStatus({this.admitted = false, this.state = DoorState.open, this.terms = const TermsState()});

  factory DoorStatus.fromJson(Json me) {
    final a = obj(me['admission']);
    return DoorStatus(admitted: boolean(a['admitted']), state: doorState(a['state']),
      terms: TermsState.fromJson(obj(me['terms'])));
  }

  final bool admitted;
  final DoorState state;
  final TermsState terms;

  bool get asksTerms => terms.asks;
}

/// Why `POST /v1/account/confirm-age` did not let someone in; null: another kind of error (the age check itself,
/// no connection).
enum DoorRefusal { inviteRequired, inviteInvalid, paused, full, termsRequired, termsChanged }

DoorRefusal? doorRefusal(Object e) => switch (e is AgoraApiException ? e.code : null) {
  'invite_required' => DoorRefusal.inviteRequired,
  'invite_invalid' => DoorRefusal.inviteInvalid,
  'paused' => DoorRefusal.paused,
  'full' => DoorRefusal.full,
  'terms_required' => DoorRefusal.termsRequired,
  'terms_changed' => DoorRefusal.termsChanged,
  _ => null,
};

enum InviteCheck { ready, invalid, paused, full }

/// A typed or pasted code, or a whole invite link, as AGORA-XXXXX-XXXXX-XXXXX-XXXXX; null when it cannot be one.
/// The same reading as the server (waitlist/invites.py `normalise_code`) and the web (lib/auth/invite.ts).
String? normaliseInviteCode(String text) {
  var t = text.trim();
  final i = t.lastIndexOf('code=');
  if (i >= 0) t = t.substring(i + 5).split('&').first;
  t = t.replaceAll(RegExp(r'[\s\-\u2010-\u2015]'), '').toUpperCase();
  if (t.length == 25 && t.startsWith('AGORA')) t = t.substring(5);
  t = t.replaceAll(RegExp('[IL]'), '1').replaceAll('O', '0');
  if (!RegExp(r'^[0-9ABCDEFGHJKMNPQRSTVWXYZ]{20}$').hasMatch(t)) return null;
  return 'AGORA-${[for (var n = 0; n < 20; n += 5) t.substring(n, n + 5)].join('-')}';
}

/// Joining Agora: `account/admission_routes.py` and the public part of `waitlist/invite_routes.py`.
class AdmissionClient {
  AdmissionClient(this.http);

  final JsonHttp http;

  static const _v = '/v1';

  Future<DoorStatus> status() async => DoorStatus.fromJson(obj(await http.get('$_v/account/me')));

  Future<InviteCheck> checkInvite(String code) async =>
    switch (obj(await http.post('$_v/waitlist/invites/check', body: {'code': code}))['status']) {
      'ready' => InviteCheck.ready,
      'paused' => InviteCheck.paused,
      'full' => InviteCheck.full,
      _ => InviteCheck.invalid,
    };

  /// The one-time sign-up check. The server uses an invite up only when the person is let in.
  Future<void> join(DateTime birthDate, {String? inviteCode, String? termsVersion}) =>
    http.post('$_v/account/confirm-age', body: {
      'birth_date': birthDateString(birthDate),
      'invite_code': ?inviteCode,
      'terms_version': ?termsVersion,
    });

  /// A member accepts the version in force (asked once per version).
  Future<void> acceptTerms(String version) =>
    http.post('$_v/account/terms/accept', body: {'version': version});
}
