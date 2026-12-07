import 'package:material_ui/material_ui.dart';

import '../services.dart';
import '../vault/vault_crypto.dart';
import '../vault/vault_fingerprint.dart';
import '../vault/vault_keys.dart';
import '../widgets/loader.dart';

const vaultReauthText = 'For your safety, replacing your vault key needs a fresh sign-in (within the last '
  '5 minutes). Sign in again, then the key is replaced.';

/// The guarded key replacement (server: vault/keys.py, audit H8; web:
/// lib/vault/keyChange.ts). Shows the fingerprint of the key the account has
/// now and asks before replacing it; asks for a fresh sign-in when the server
/// wants one. Returns the new identity, or null when the member cancelled.
Future<VaultIdentity?> replaceVaultKeyFlow(BuildContext context, VaultKeys keys, VaultKeyExists exists) async {
  var e = exists;
  var changedAgain = false;
  while (true) {
    if (!context.mounted) return null;
    final fp = e.currentFingerprint;
    if (fp == null) {
      showAgoraSnack(context, 'Could not read the current key fingerprint. Try again later.');
      return null;
    }
    final ok = await showDialog<bool>(context: context, builder: (context) => AlertDialog(
      title: const Text('Replace your vault key?'),
      content: SingleChildScrollView(child: Text([
        if (changedAgain) 'Your vault key changed again in the meantime.\n',
        'This account already has a vault key, probably from another phone or the web. Its fingerprint:',
        formatFingerprint(fp),
        '\nIf you replace it with a new key made on this phone, entries locked to the old key cannot be '
          'opened here, and your connections are told that your key changed. If you still have the old key '
          '(another phone, or your key backup on the web), use that instead.',
        '\nNew key on this phone: ${formatFingerprint(vaultFingerprint(e.pending.publicKeyB64))}',
      ].join('\n'))),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
        FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Replace key')),
      ]));
    if (ok != true || !context.mounted) return null;
    try {
      return await keys.replace(e.pending, fp);
    } on VaultKeyExists catch (again) {
      e = again;
      changedAgain = true;
      continue;
    } on VaultReauthRequired {
      if (!context.mounted) return null;
      final signIn = await showDialog<bool>(context: context, builder: (context) => AlertDialog(
        title: const Text('Sign in again'),
        content: const Text(vaultReauthText),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Sign in again')),
        ]));
      if (signIn != true || !context.mounted) return null;
      await AgoraScope.of(context).tokens.signInAgain();
      try {
        return await keys.replace(e.pending, fp);
      } on VaultKeyExists catch (again) {
        e = again;
        changedAgain = true;
        continue;
      } on VaultReauthRequired {
        if (context.mounted) showAgoraSnack(context, 'The sign-in was not fresh enough. Please try again.');
        return null;
      }
    }
  }
}
