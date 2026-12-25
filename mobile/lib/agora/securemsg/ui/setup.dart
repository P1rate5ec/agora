/// Making this phone one of the member's secure-messages devices: new keys, or a backup file.
library;

import 'dart:convert' show utf8;
import 'dart:typed_data' show Uint8List;

import 'package:file_picker/file_picker.dart' as file_picker;
import 'package:flutter/foundation.dart' show TargetPlatform, defaultTargetPlatform;
import 'package:material_ui/material_ui.dart';

import '../../../model/binding.dart';
import '../../auth/reauth.dart';
import '../../services.dart';
import '../backup.dart';
import '../base.dart' show SecureError;
import '../client.dart';
import 'home.dart' show AboutSecureMessages;
import 'parts.dart';

typedef PickedBackup = ({String name, Uint8List bytes});

/// Opens the phone's file picker for a backup file; null when the member backed out. Replaced in tests.
Future<PickedBackup?> Function() pickBackup = _pickBackup;

Future<PickedBackup?> _pickBackup() async {
  final files = await ZulipBinding.instance.pickFiles(type: file_picker.FileType.any);
  final f = files.firstOrNull;
  if (f == null) return null;
  if (await f.length() > maxBackupBytes) throw const SecureError('bad_backup', 'This is not an Agora secure-messages backup.');
  return (name: f.name, bytes: await f.readAsBytes());
}

String defaultDeviceName() => switch (defaultTargetPlatform) {
  TargetPlatform.iOS => 'iPhone', TargetPlatform.android => 'Android phone', _ => 'This device' };

const eraseDamagedText = 'The secure messages stored on this phone, which cannot be opened, are deleted for good.';

class SetupView extends StatefulWidget {
  const SetupView({super.key, required this.owner, this.damaged, this.note, required this.onReady});

  final String owner;
  final String? damaged, note;
  final void Function(SecureDevice device, String? note) onReady;

  @override
  State<SetupView> createState() => _SetupViewState();
}

class _SetupViewState extends State<SetupView> with SecureWork {
  final _name = TextEditingController(text: defaultDeviceName());
  final _pass = TextEditingController();
  bool _restore = false;
  PickedBackup? _file;

  @override
  void dispose() {
    _name.dispose();
    _pass.dispose();
    super.dispose();
  }

  Future<void> _go() async {
    final secure = AgoraScope.of(context).secure;
    final file = _file, name = _name.text.trim();
    if (_restore && (file == null || _pass.text.isEmpty)) {
      setState(() => problem = SecureError('bad_backup', file == null ? 'Choose your backup file first.' : 'Type the passphrase of the backup.'));
      return;
    }
    if (widget.damaged != null && !await confirmAndRun(context, title: 'Delete what is stored here?', body: eraseDamagedText,
        action: 'Delete and go on', danger: true, run: () async {})) {
      return;
    }
    if (!mounted) return;
    (SecureDevice, String?)? done;
    await work(() async {
      final data = _restore ? await openBackup(utf8.decode(file!.bytes, allowMalformed: true), _pass.text, widget.owner) : null;
      if (!mounted) return;
      done = await withRecentSignIn(context, why: 'set up secure messages on this phone', () async {
        if (data == null) return (await secure.create(widget.owner, name), null);
        final r = await secure.restore(widget.owner, name, data);
        return (r.device, r.newKey ? 'Your messages are back. The old key had been removed from your account, so this phone has a new one.'
          : 'Your messages, contacts and keys are back.');
      });
    });
    if (done case (final device, final note)? when mounted) widget.onReady(device, note);
  }

  @override
  Widget build(BuildContext context) => PageColumn(children: [
    if (widget.note != null) Padding(padding: const EdgeInsets.only(bottom: 12), child: Semantics(liveRegion: true, child: Text(widget.note!))),
    if (widget.damaged != null) NoticeBox(title: 'The messages here cannot be opened', children: [Text(widget.damaged!)]),
    Text('Private one-to-one and small-group messages that Agora cannot read.', style: Theme.of(context).textTheme.titleMedium),
    const SizedBox(height: 12),
    const Text(AboutSecureMessages.caution),
    Align(alignment: AlignmentDirectional.centerStart, child: TextButton(
      onPressed: () => openPage<void>(context, const AboutSecureMessages()), child: const Text('What this protects, and what it does not'))),
    const SizedBox(height: 8),
    RadioGroup<bool>(groupValue: _restore, onChanged: (v) => setState(() { _restore = v ?? false; problem = null; }),
      child: const Column(children: [
        RadioListTile<bool>(key: Key('setup-new'), value: false, contentPadding: EdgeInsets.zero, title: Text('Make new keys'),
          subtitle: Text('They are made on this phone. Only the public key is sent to Agora.')),
        RadioListTile<bool>(key: Key('setup-restore'), value: true, contentPadding: EdgeInsets.zero, title: Text('Restore a backup'),
          subtitle: Text('A backup file saved in secure messages, on the web or on a phone')),
      ])),
    const SizedBox(height: 8),
    if (_restore) ...[
      const Text('This brings back your keys, contacts and messages, and this phone takes the place of the device the backup came from. '
        'Do not keep using both: new messages would reach only one of them.'),
      const SizedBox(height: 12),
      OutlinedButton(key: const Key('setup-file'), onPressed: busy ? null : () => work(() async {
        final f = await pickBackup();
        if (f != null && mounted) setState(() => _file = f);
      }), child: Text(_file == null ? 'Choose the backup file' : 'File: ${_file!.name}')),
      const SizedBox(height: 12),
      SecretField(key: const Key('setup-pass'), controller: _pass, label: 'Passphrase of the backup'),
    ] else const Text('If you already use secure messages somewhere else, you approve this phone there next. '
      'Your own PGP key can only be brought in on the web.'),
    const SizedBox(height: 12),
    TextField(key: const Key('setup-name'), controller: _name, maxLength: 40, decoration: const InputDecoration(
      labelText: 'Name for this phone', helperText: 'Only you see it, to tell your devices apart. Agora stores it.', helperMaxLines: 3)),
    if (problem != null) Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: ProblemText(problem!.message)),
    const SizedBox(height: 8),
    FilledButton(key: const Key('setup-go'), onPressed: busy ? null : _go,
      child: Text(busy ? 'Working…' : _restore ? 'Restore' : 'Create keys on this phone')),
  ]);
}
