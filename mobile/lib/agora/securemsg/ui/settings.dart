/// The backup file, and erasing everything from this phone.
library;

import 'dart:convert' show utf8;

import 'package:material_ui/material_ui.dart';
import 'package:share_plus/share_plus.dart';

import '../base.dart' show SecureError;
import '../client.dart';
import 'parts.dart';

/// Hands the locked file to the phone's share sheet (Save to Files, ...). False when the member closed it. Replaced in tests.
Future<bool> Function(String name, String text, Rect? origin) saveBackup = _saveBackup;

Future<bool> _saveBackup(String name, String text, Rect? origin) async {
  final r = await SharePlus.instance.share(ShareParams(files: [XFile.fromData(utf8.encode(text), mimeType: 'application/json', name: name)],
    fileNameOverrides: [name], sharePositionOrigin: origin));
  return r.status != ShareResultStatus.dismissed;
}

class SecureSettingsScreen extends StatefulWidget {
  const SecureSettingsScreen({super.key, required this.device, required this.onErased});

  final SecureDevice device;
  final Future<void> Function() onErased;

  @override
  State<SecureSettingsScreen> createState() => _SecureSettingsScreenState();
}

class _SecureSettingsScreenState extends State<SecureSettingsScreen> with SecureWork {
  final _pass = NewPassphrase();
  final _button = GlobalKey();
  String? _note;

  SecureDevice get _d => widget.device;

  @override
  void dispose() {
    _pass.dispose();
    super.dispose();
  }

  Future<void> _make() async {
    if (_pass.problem case final p?) {
      setState(() => problem = SecureError('weak_passphrase', p));
      return;
    }
    setState(() => _note = null);
    await work(() async {
      final text = await _d.backup(_pass.value);
      final box = _button.currentContext?.findRenderObject() as RenderBox?;
      final day = dayText(DateTime.now());
      if (!await saveBackup('agora-secure-messages-$day.agorabackup', text, box == null ? null : box.localToGlobal(Offset.zero) & box.size)) return;
      await _d.backupSaved();
      if (mounted) setState(() => _note = 'Backup made. Keep the file and its passphrase in different places.');
    });
  }

  Future<void> _erase() async {
    final done = await askThen(context, title: 'Delete everything here?', body: 'This phone leaves your secure-messages devices, and its keys '
      'and messages are deleted for good. Make a backup first if you want to keep them. Without a connection, also remove this phone in '
      'My devices on another device.', action: 'Delete', danger: true, run: () async {
        try {
          if (_d.state.deviceState != 'removed') await _d.revoke(_d.state.deviceId);
        } on Object { /* deleting here goes ahead; the question said what is left to do */ }
      });
    if (done) await widget.onErased();
  }

  @override
  Widget build(BuildContext context) => SecurePage(device: _d, title: (_) => const Text('Backup and settings'), body: (context) {
    final at = _d.state.backupAt, theme = Theme.of(context).textTheme;
    return PageColumn(children: [
      Semantics(header: true, child: Text('Backup', style: theme.titleMedium)),
      const SizedBox(height: 8),
      const Text('One encrypted file with your keys, contacts and messages. Without it, losing this phone means losing your messages. '
        'Disappearing messages are not included. The file also opens on the web.'),
      const SizedBox(height: 8),
      Text(at == null ? 'You have not made a backup yet.' : 'Last backup ${dayOf(at)}. Newer messages are not in it.', style: theme.bodySmall),
      const SizedBox(height: 16),
      PassphraseFields(pass: _pass, label: 'Passphrase for the backup file'),
      const SizedBox(height: 8),
      const Text('Anyone with the file and this passphrase can read your messages and write as you.'),
      if (problem != null) Padding(padding: const EdgeInsets.only(top: 8), child: ProblemText(problem!.message)),
      if (_note != null) Padding(padding: const EdgeInsets.only(top: 8), child: Semantics(liveRegion: true, child: Text(_note!))),
      const SizedBox(height: 12),
      Buttons([FilledButton(key: _button, onPressed: busy ? null : _make, child: Text(busy ? 'Making the backup…' : 'Make a backup file'))]),
      const Divider(height: 40),
      Semantics(header: true, child: Text('On this phone', style: theme.titleMedium)),
      const SizedBox(height: 8),
      const Text('Your messages are locked with a key in this phone’s keychain. That key is not part of the phone’s own backups, so a new phone needs '
        'the backup file above, or new keys that you approve from here.'),
      const SizedBox(height: 12),
      Buttons([OutlinedButton(key: const Key('secure-erase'), onPressed: busy ? null : _erase, child: const Text('Delete secure messages from this phone'))]),
    ]);
  });
}
