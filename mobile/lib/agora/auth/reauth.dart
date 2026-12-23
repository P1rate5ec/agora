import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import '../services.dart';
import '../widgets/loader.dart';
import 'device_wipe.dart';
import 'oidc_browser.dart' show SignInCancelled;

const otherMemberText = 'You signed in as a different member, so nothing was changed and you were signed out. '
  'Sign in again with your own account.';

/// Runs [call]; when the server wants a recent sign-in first (401 `reauth_required`), asks, opens the sign-in
/// page in the system browser and runs [call] once more. [why] finishes "To keep your account safe, sign in
/// again to ...". Null when the member backed out, or a different member signed in (they are signed out).
Future<T?> withRecentSignIn<T>(BuildContext context, Future<T> Function() call, {required String why}) async {
  try {
    return await call();
  } on AgoraApiException catch (e) {
    if (e.code != 'reauth_required') rethrow;
  }
  if (!context.mounted) return null;
  final s = AgoraScope.of(context);
  final ok = await showDialog<bool>(context: context, builder: (c) => AlertDialog(
    title: const Text('Sign in again'),
    content: Text('To keep your account safe, sign in again to $why. The sign-in page opens in your browser '
      'and brings you back here.'),
    actions: [
      TextButton(onPressed: () => Navigator.pop(c), child: const Text('Cancel')),
      FilledButton(key: const Key('reauth-go'), onPressed: () => Navigator.pop(c, true),
        child: const Text('Sign in again')),
    ]));
  if (ok != true || !context.mounted) return null;
  final nav = Navigator.of(context);
  final messenger = ScaffoldMessenger.maybeOf(context);
  try {
    await s.tokens.signInAgain();
  } on SignInCancelled {
    return null;
  }
  if (!await sameMemberOrLeave(s, nav, messenger)) return null;
  try {
    return await call();
  } on AgoraApiException catch (e) {
    if (e.code != 'reauth_required') rethrow;
    if (context.mounted) showAgoraSnack(context, 'The sign-in was not fresh enough. Please try again.');
    return null;
  }
}

/// After any browser trip that can switch accounts: true when the same member came back. Otherwise the other
/// member has been signed out (auth/device_wipe.dart confirmSameMember), we say so and return to the first screen.
Future<bool> sameMemberOrLeave(AgoraServices s, NavigatorState nav, ScaffoldMessengerState? messenger) async {
  if (await confirmSameMember(s)) return true;
  messenger?.showSnackBar(const SnackBar(content: Text(otherMemberText)));
  if (nav.mounted) nav.popUntil((r) => r.isFirst);
  return false;
}
