/// Account controls the web has under Settings: sign-in methods and set-up steps, recent sign-ins, privacy
/// switches, muted and restricted people, who may send requests, and how notifications are delivered.
///
/// Shapes read from `services/agora/modules/{security,account,moderation,notifications}/` on 2026-12-23.
library;

import 'agora_models.dart' show ConnectRequest;
import 'json_http.dart';
import 'mvp_models.dart' show NotificationPrefs;

/// The set-up steps the phone may start, and the sign-in server action each stands for. Anything else the
/// server might send is refused: the action goes into a sign-in request.
const setUpActions = {
  'password': 'UPDATE_PASSWORD',
  'totp': 'CONFIGURE_TOTP',
  'passkey': 'webauthn-register-passwordless',
  'recovery-codes': 'CONFIGURE_RECOVERY_AUTHN_CODES',
};

class CheckupItem {
  const CheckupItem({required this.key, required this.title, this.done = false});

  factory CheckupItem.fromJson(Json j) =>
    CheckupItem(key: str(j['key']), title: str(j['title']), done: boolean(j['done']));

  final String key;
  final String title;
  final bool done;
}

/// `GET /v1/security/overview`.
class SecurityOverview {
  const SecurityOverview({this.password = false, this.passwordSetAt, this.authenticatorApp = false,
    this.passkeys = 0, this.recoveryCodes = false, this.recoveryCodesLeft, this.twoFactor = false,
    this.checkup = const []});

  factory SecurityOverview.fromJson(Json j) => SecurityOverview(
    password: boolean(j['password']), passwordSetAt: date(j['password_set_at']),
    authenticatorApp: boolean(j['authenticator_app']), passkeys: integer(j['passkeys']),
    recoveryCodes: boolean(j['recovery_codes']),
    recoveryCodesLeft: j['recovery_codes_left'] == null ? null : integer(j['recovery_codes_left']),
    twoFactor: boolean(j['two_factor']),
    checkup: [for (final c in objList(j['checkup'])) CheckupItem.fromJson(c)]);

  final bool password;
  final DateTime? passwordSetAt;
  final bool authenticatorApp;
  final int passkeys;
  final bool recoveryCodes;

  /// Null when the server cannot tell how many are left.
  final int? recoveryCodesLeft;
  final bool twoFactor;
  final List<CheckupItem> checkup;

  /// Codes exist, and more than three are left (the web's warning line).
  bool get codesHealthy => recoveryCodes && (recoveryCodesLeft == null || recoveryCodesLeft! > 3);
}

/// A kind of browser and device the account signed in from lately. Never an address.
class KnownDevice {
  const KnownDevice({required this.device, this.firstSeen, this.lastSeen});

  factory KnownDevice.fromJson(Json j) =>
    KnownDevice(device: str(j['device']), firstSeen: date(j['first_seen']), lastSeen: date(j['last_seen']));

  final String device;
  final DateTime? firstSeen;
  final DateTime? lastSeen;
}

/// `POST /v1/security/sign-out-everywhere`: what ended, and what did not (security/signout.py `member_words`).
class SignOutResult {
  const SignOutResult({required this.message, this.stillOpen = const [], this.complete = false});

  factory SignOutResult.fromJson(Json j) {
    final open = strList(j['still_open']);
    final message = str(j['message']).trim();
    return SignOutResult(message: message.isEmpty ? unknown : message, stillOpen: open,
      complete: boolean(j['complete']) && open.isEmpty);
  }

  /// When the server does not say how it went, nothing is claimed for the other devices.
  static const unknown = 'You are signed out on this phone. Agora did not say whether everything ended on your '
    'other devices, so sign out there too if you can.';

  /// The server's own words for the member.
  final String message;

  /// Each part that may still be open, in plain words.
  final List<String> stillOpen;
  final bool complete;
}

/// `GET|PUT /v1/account/privacy`: switch name to value, in the order shown.
class PrivacySwitches {
  const PrivacySwitches(this.values);

  factory PrivacySwitches.fromJson(Json j) => PrivacySwitches({
    // A switch the server does not send is not shown.
    for (final k in keys) if (j[k] is bool) k: j[k] as bool});

  static const keys = ['appear_in_search', 'discoverable_by_email', 'search_engine_indexing',
    'show_online_status', 'read_receipts'];

  final Map<String, bool> values;

  PrivacySwitches having(String key, bool on) => PrivacySwitches({...values, key: on});
}

/// Someone this member muted or restricted.
class QuietPerson {
  const QuietPerson({required this.userId, this.displayName = 'Member'});

  factory QuietPerson.fromJson(Json j) =>
    QuietPerson(userId: str(j['user_id']), displayName: str(j['display_name'], 'Member'));

  final String userId;
  final String displayName;
}

/// `GET|PUT /v1/moderation/contact-prefs`.
class ContactPrefs {
  const ContactPrefs({this.allow = 'everyone', this.outside = 'filter', this.limited = false});

  factory ContactPrefs.fromJson(Json j) => ContactPrefs(allow: str(j['allow'], 'everyone'),
    outside: str(j['outside'], 'filter'), limited: boolean(j['limited']));

  /// everyone | fields | groups | nobody.
  final String allow;

  /// filter | refuse: what happens to requests from anyone else.
  final String outside;

  /// The server also limits who can send requests to this member, whatever they choose.
  final bool limited;
}

/// `GET /v1/notifications/controls`: preferences plus pause and e-mail delivery.
class DeliveryControls {
  const DeliveryControls({this.prefs = const NotificationPrefs(), this.pausedUntil, this.pausedIndefinitely = false,
    this.emailAddress, this.digestKinds = 0, this.noticeKinds, this.emailOptedOut = false, this.emailIncludeBody = false,
    this.digestEvery, this.emailProblem});

  factory DeliveryControls.fromJson(Json j) {
    final e = obj(j['email']);
    return DeliveryControls(prefs: NotificationPrefs.fromJson(j), pausedUntil: date(j['paused_until']),
      pausedIndefinitely: boolean(j['paused_indefinitely']), emailAddress: strOrNull(e['address']),
      digestKinds: strList(e['digest_kinds']).length,
      noticeKinds: e['notice_kinds'] is List ? strList(e['notice_kinds']).length : null, emailOptedOut: boolean(e['opted_out']),
      emailIncludeBody: boolean(j['email_include_body']), digestEvery: strOrNull(j['digest_every']),
      emailProblem: strOrNull(e['problem']));
  }

  final NotificationPrefs prefs;
  final DateTime? pausedUntil;
  final bool pausedIndefinitely;
  final String? emailAddress;
  final int digestKinds;

  /// How many kinds are e-mailed at once; null from a server that has only the digest.
  final int? noticeKinds;
  final bool emailOptedOut;
  final bool emailIncludeBody;

  /// `daily` or `weekly`; null from a server that has only the daily digest.
  final String? digestEvery;

  /// Why Agora stopped writing to the address: `bounce`, `complaint`, or null.
  final String? emailProblem;

  bool isPaused(DateTime now) => pausedIndefinitely || (pausedUntil?.isAfter(now) ?? false);
}

class AccountControlsClient {
  AccountControlsClient(this.http);

  final JsonHttp http;
  static const _v = '/v1';

  static String _id(String id) => Uri.encodeComponent(id);

  // ---- sign-in and security ----------------------------------------------

  Future<SecurityOverview> security() async =>
    SecurityOverview.fromJson(obj(await http.get('$_v/security/overview')));

  Future<List<KnownDevice>> knownDevices() async =>
    [for (final d in objList(obj(await http.get('$_v/security/known-devices'))['items'])) KnownDevice.fromJson(d)];

  /// Asks the server which sign-in page step [method] (a key of [setUpActions]) is. The server is asked first
  /// so that its answer when sign-in settings are unavailable is shown before any browser opens.
  Future<String> setUpAction(String method) async {
    final action = str(obj(await http.get('$_v/security/setup/$method'))['action']);
    if (action != setUpActions[method]) throw StateError('unexpected set-up step');
    return action;
  }

  // ---- privacy ------------------------------------------------------------

  Future<PrivacySwitches> privacy() async =>
    PrivacySwitches.fromJson(obj(await http.get('$_v/account/privacy')));

  Future<PrivacySwitches> setPrivacy(String key, bool on) async =>
    PrivacySwitches.fromJson(obj(await http.put('$_v/account/privacy', body: {key: on})));

  /// "Take a break": the account is hidden until the member signs in and keeps it.
  Future<void> deactivate() => http.post('$_v/account/deactivate');

  // ---- people kept at a distance ------------------------------------------

  Future<List<QuietPerson>> muted() async =>
    [for (final p in objList(await http.get('$_v/moderation/mutes'))) QuietPerson.fromJson(p)];

  Future<void> mute(String userId) => http.post('$_v/moderation/mutes/${_id(userId)}');

  Future<void> unmute(String userId) => http.delete('$_v/moderation/mutes/${_id(userId)}');

  Future<List<QuietPerson>> restricted() async =>
    [for (final p in objList(await http.get('$_v/moderation/restricts'))) QuietPerson.fromJson(p)];

  Future<void> restrict(String userId) => http.post('$_v/moderation/restricts/${_id(userId)}');

  Future<void> unrestrict(String userId) => http.delete('$_v/moderation/restricts/${_id(userId)}');

  Future<ContactPrefs> contactPrefs() async =>
    ContactPrefs.fromJson(obj(await http.get('$_v/moderation/contact-prefs')));

  Future<ContactPrefs> setContactPrefs({required String allow, required String outside}) async =>
    ContactPrefs.fromJson(obj(await http.put('$_v/moderation/contact-prefs',
      body: {'allow': allow, 'outside': outside})));

  /// Requests that skipped the inbox (`GET /v1/requests/incoming?folder=filtered`).
  Future<List<ConnectRequest>> filteredRequests() async => [
    for (final r in objList(await http.get('$_v/requests/incoming', query: {'folder': 'filtered'})))
      ConnectRequest.fromJson(r)];

  // ---- notification delivery ----------------------------------------------

  Future<DeliveryControls> delivery() async =>
    DeliveryControls.fromJson(obj(await http.get('$_v/notifications/controls')));

  /// [duration]: `1h`, `8h`, `24h` or `forever`.
  Future<void> pause(String duration) => http.post('$_v/notifications/pause', body: {'duration': duration});

  Future<void> resume() => http.delete('$_v/notifications/pause');

  Future<void> setQuietHours({required String start, required String end, required String timezone}) =>
    http.put('$_v/notifications/preferences',
      body: {'quiet_start': start, 'quiet_end': end, 'timezone': timezone});

  Future<void> clearQuietHours() => http.put('$_v/notifications/preferences', body: {'clear_quiet': true});

  Future<void> setEmail({bool? optOut, bool? includeBody, String? language, String? digestEvery}) =>
    http.put('$_v/notifications/preferences', body: {'email_opt_out': ?optOut, 'email_include_body': ?includeBody,
      'language': ?language, 'digest_every': ?digestEvery});

  /// "My mailbox works again": Agora writes to the address once more.
  Future<void> retryMail() => http.post('$_v/notifications/mail-retry');

  /// Sends one test notification; returns how many devices it went to.
  Future<int> sendTest() async => integer(obj(await http.post('$_v/notifications/test'))['devices']);
}
