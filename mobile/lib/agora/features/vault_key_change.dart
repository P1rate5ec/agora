import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart' show AgoraApiException;
import '../auth/device_wipe.dart';
import '../services.dart';
import '../vault/vault_crypto.dart';
import '../vault/vault_fingerprint.dart';
import '../vault/vault_keys.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';

const vaultReauthText = 'For your safety, replacing your vault key needs a fresh sign-in (within the last '
  '5 minutes). Sign in again, then the key is replaced.';

const recoveryReauthText = 'For your safety, changing your recovery key needs a fresh sign-in. Sign in again, then it goes on here.';

const contactsReauthText = 'For your safety, changing your trusted contacts needs a fresh sign-in. Sign in again, then it goes on here.';

const differentMemberText = 'You signed in as a different member, so nothing was changed and you were signed out. '
  'Sign in again as the member who owns this vault.';

/// The guarded key replacement (server: vault/keys.py, audit H8; web:
/// lib/vault/keyChange.ts). Shows the fingerprint of the key the account has
/// now and asks before replacing it; asks for a fresh sign-in when the server
/// wants one. [onPhone]: the replacing key is already this phone's, not a new
/// one. Returns the new identity, or null when the member cancelled or it failed.
Future<VaultIdentity?> replaceVaultKeyFlow(BuildContext context, VaultKeys keys, VaultKeyExists exists,
    {bool onPhone = false}) async {
  var e = exists;
  var changedAgain = false;
  var signedInAgain = false;
  while (true) {
    if (!context.mounted) return null;
    final fp = e.currentFingerprint;
    if (fp == null) {
      showAgoraSnack(context, 'Could not read the current key fingerprint. Try again later.');
      return null;
    }
    if (!signedInAgain || changedAgain) {
      final ok = await _askReplace(context, e, fp, changedAgain: changedAgain, onPhone: onPhone);
      if (ok != true || !context.mounted) return null;
      changedAgain = false;
    }
    try {
      return await keys.replace(e.pending, fp);
    } on VaultKeyExists catch (again) {
      e = again;
      changedAgain = true;
    } on VaultReauthRequired {
      if (!context.mounted) return null;
      if (signedInAgain) {
        showAgoraSnack(context, 'The sign-in was not fresh enough. Please try again.');
        return null;
      }
      if (!await signInAgainFor(context, vaultReauthText)) return null;
      signedInAgain = true;
    } on Object catch (problem) {
      if (context.mounted) showAgoraError(context, problem, doing: 'replace the key');
      return null;
    }
  }
}

Future<bool?> _askReplace(BuildContext context, VaultKeyExists e, String fp,
    {required bool changedAgain, required bool onPhone}) =>
  showDialog<bool>(context: context, builder: (context) => AlertDialog(
    title: const Text('Replace your vault key?'),
    content: SingleChildScrollView(child: Text([
      if (changedAgain) 'Your vault key changed again in the meantime.\n',
      'Your account uses a vault key from another device. Its fingerprint:',
      formatFingerprint(fp),
      '\n${onPhone ? 'If you replace it with the key on this phone' : 'If you replace it with a new key made on this phone'}, '
        'entries locked to the other key cannot be opened with it, and your connections are told that your key '
        'changed. If you still have the other key (another device, or your key backup), use that instead.',
      '\n${onPhone ? 'Key' : 'New key'} on this phone: ${formatFingerprint(vaultFingerprint(e.pending.publicKeyB64))}',
    ].join('\n'))),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
      FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Replace key')),
    ]));

/// Runs [run]; when the server wants a sign-in within the last minutes first (401 `reauth_required`), asks for one and
/// runs it once more. False when the member did not sign in again.
Future<bool> withFreshSignIn(BuildContext context, String why, Future<void> Function() run) async {
  try {
    await run();
    return true;
  } on AgoraApiException catch (e) {
    if (e.statusCode != 401 || e.code != 'reauth_required') rethrow;
  }
  if (!context.mounted || !await signInAgainFor(context, why)) return false;
  await run();
  return true;
}

/// True when the same member signed in again.
Future<bool> signInAgainFor(BuildContext context, String why) async {
  final signIn = await showDialog<bool>(context: context, builder: (context) => AlertDialog(
    title: const Text('Sign in again'),
    content: Text(why),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
      FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Sign in again')),
    ]));
  if (signIn != true || !context.mounted) return false;
  final services = AgoraScope.of(context);
  final nav = Navigator.of(context);
  final messenger = ScaffoldMessenger.maybeOf(context);
  try {
    await services.tokens.signInAgain();
    // The login form can sign in a different member (review R6): never replace the key with this phone's
    // seed under someone else's token. Abort, sign them out (the owner's vault seed stays, rule as Sign out).
    if (await confirmSameMember(services)) return true;
  } on Object {
    messenger?.showSnackBar(const SnackBar(content: Text('You were not signed in again, so nothing was changed.')));
    return false;
  }
  messenger?.showSnackBar(const SnackBar(content: Text(differentMemberText)));
  if (nav.mounted) nav.popUntil((r) => r.isFirst);
  return false;
}
