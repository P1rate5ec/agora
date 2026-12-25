import 'package:material_ui/material_ui.dart';

import '../services.dart';
import '../vault/screens/entries.dart';
import '../vault/screens/key.dart';
import '../vault/screens/recovery.dart';
import '../vault/screens/shared_with_me.dart';
import '../vault/vault_api.dart';
import '../vault/vault_fingerprint.dart';
import '../vault/vault_keys.dart';
import '../vault/vault_ui.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'launch_features.dart';
import 'vault_key_change.dart';

/// Idea Vault: my entries and what others share with me. Content is encrypted on the phone; the server only gets
/// ciphertext plus a salted, keyed commitment that is sealed with a time stamp. The screens are in `vault/screens/`.
class VaultScreen extends StatefulWidget {
  const VaultScreen({super.key, this.initialTab = 0});

  /// [sharedTab] for "something was shared with you".
  final int initialTab;
  static const sharedTab = 1;

  @override
  State<VaultScreen> createState() => _VaultScreenState();
}

class _VaultScreenState extends State<VaultScreen> with SingleTickerProviderStateMixin {
  late final TabController _tabs = TabController(length: 2, vsync: this, initialIndex: widget.initialTab)
    ..addListener(() => setState(() {}));
  final _entries = GlobalKey<VaultEntriesTabState>();
  bool _canAdd = false;
  bool _later = false;

  @override
  void dispose() {
    _tabs.dispose();
    super.dispose();
  }

  Future<(VaultKeyState, _Recovery)> _load(AgoraServices s, VaultKeys keys) async {
    final state = await keys.state();
    final recovery = await _Recovery.load(s.features.vault, state);
    if (mounted) setState(() => _canAdd = state.me != null);
    return (state, recovery);
  }

  @override
  Widget build(BuildContext context) {
    final s = AgoraScope.of(context);
    final keys = VaultKeys(s.store, s.features);
    // Reached from an old notification while the vault is off for this member.
    if (s.launchFeatures.channels.isNotEmpty && !s.launchFeatures.isOn(Feature.vault)) {
      return Scaffold(appBar: AppBar(title: const Text('Idea Vault')),
        body: emptyList('The Idea Vault is not available for your account right now.'));
    }
    return Scaffold(
      appBar: AppBar(title: const Text('Idea Vault'),
        bottom: TabBar(controller: _tabs, tabs: const [Tab(text: 'My entries'), Tab(text: 'Shared with me')])),
      floatingActionButton: !_canAdd || _tabs.index != 0 ? null : FloatingActionButton(tooltip: 'New entry',
        onPressed: () => _entries.currentState?.add(), child: const Icon(Icons.add)),
      body: AgoraLoader<(VaultKeyState, _Recovery)>(load: () => _load(s, keys), builder: (context, data, reload) {
        final (state, recovery) = data;
        final me = state.me;
        return TabBarView(controller: _tabs, children: [
          VaultEntriesTab(key: _entries, keys: keys, identity: me, settled: state.exists == null,
            header: _header(context, keys, state, recovery, reload)),
          SharedWithMeTab(key: ValueKey(me?.publicKeyB64), keys: keys, identity: me),
        ]);
      }));
  }

  List<Widget> _header(BuildContext context, VaultKeys keys, VaultKeyState state, _Recovery recovery,
      Future<void> Function() reload) {
    final me = state.me;
    final exists = state.exists;
    Future<void> then(Future<Object?> opened) async {
      await opened;
      if (!mounted) return;
      await reload();
      await _entries.currentState?.refresh();
    }
    return [
      const HelpText('$vaultPromise The time stamp proves the entry existed then; it is not a patent or legal advice.',
        padding: EdgeInsets.fromLTRB(16, 16, 16, 8)),
      if (exists != null) VaultNote(kind: VaultNoteKind.problem,
        title: me == null ? 'Your account has a vault key from another device' : 'Your account uses a different vault key',
        'Fingerprint ${formatFingerprint(exists.currentFingerprint ?? '')}\n\n${me == null
          ? 'Entries locked to it cannot be opened on this phone until that key is here. If you can, bring it back with your '
            'key backup file, your recovery key or your trusted contacts. A new key can replace it, but not open what it locked.'
          : "New shares to you are locked to that key, not to this phone's. If you did not set up the vault on another device, "
            'someone else may have: change your password and sign out your other sessions.'}',
        actions: [
          FilledButton(onPressed: () => then(restoreFromKeyFile(context, keys)), child: const Text('Use a key backup file')),
          OutlinedButton(onPressed: () => then(openVault<void>(context, VaultRecoveryScreen(keys: keys))),
            child: const Text('Recovery options')),
          TextButton(onPressed: () async {
            final now = await replaceVaultKeyFlow(context, keys, exists, onPhone: me != null);
            // Cancelled, or signed out as someone else: nothing to look up again.
            if (now != null || (mounted && me == null && await keys.local() != null)) await then(Future.value());
          }, child: const Text('Replace')),
        ]),
      if (recovery.asked > 0) VaultNote(kind: VaultNoteKind.warning,
        recovery.asked == 1 ? 'Someone who trusts you asks for help getting back into their vault.'
          : '${recovery.asked} people who trust you ask for help getting back into their vaults.',
        actions: [FilledButton(onPressed: () => then(openVault<void>(context, VaultRecoveryScreen(keys: keys))),
          child: const Text('Look at it'))]),
      if (exists == null && !_later && recovery.advice != null) VaultNote(kind: VaultNoteKind.warning,
        title: recovery.advice!.$1, recovery.advice!.$2, actions: [
          FilledButton(onPressed: () => then(openVault<void>(context, VaultRecoveryScreen(keys: keys))),
            child: Text(recovery.advice!.$3)),
          TextButton(onPressed: () => setState(() => _later = true), child: const Text('Later')),
        ]),
      if (me != null) ListTile(leading: const AgoraGlyph('key'), title: const Text("This phone's vault key"),
        subtitle: Text(formatFingerprint(vaultFingerprint(me.publicKeyB64), groups: 4)),
        trailing: const Icon(Icons.chevron_right),
        onTap: () => then(openVault<void>(context, VaultKeyScreen(keys: keys)))),
    ];
  }
}

/// What the vault's front page says about recovery. Never stops the vault from opening: unknown means nothing is said.
class _Recovery {
  const _Recovery({this.advice, this.asked = 0});

  /// Title, text and button when losing this phone would mean losing the vault.
  final (String, String, String)? advice;

  /// People waiting for this member's answer.
  final int asked;

  static Future<_Recovery> load(VaultClient vault, VaultKeyState state) async {
    (String, String, String)? advice;
    var asked = 0;
    try {
      final backup = await vault.backup();
      final holds = backup?.keyFingerprint, me = state.me;
      if (backup == null) {
        advice = ('There is no way back in yet', 'If you lose this phone, your vault is gone: Agora cannot open it for you.',
          'Set up a recovery key');
      } else if (holds != null && me != null && holds != vaultFingerprint(me.publicKeyB64)) {
        // By key, not by date: a key that was restored is newer than its backup, and the backup still fits.
        advice = ('Your recovery key is out of date', 'It was made for another vault key and cannot bring this one back.',
          'Make a new recovery key');
      }
    } on Object {
      // Nothing is said.
    }
    try {
      asked = (await vault.incoming()).length;
    } on Object {
      // Nothing is said.
    }
    return _Recovery(advice: advice, asked: asked);
  }
}
