import 'dart:convert';
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';

import '../../api/json_http.dart' show AgoraApiException, Json;
import '../../services.dart';
import '../../widgets/parts.dart';
import '../vault_content.dart';
import '../vault_crypto.dart';
import '../vault_files.dart';
import '../vault_problem.dart';
import '../vault_ui.dart';

const vaultKinds = {'idea': 'Idea', 'data': 'Data', 'method': 'Method', 'draft': 'Draft', 'file': 'File', 'other': 'Other'};
const _titleMax = 200;

/// A note or a file, encrypted on this phone before it is sent. Closes with a line that says what was done.
class NewVaultEntryScreen extends StatefulWidget {
  const NewVaultEntryScreen({super.key, required this.identity});

  final VaultIdentity identity;

  @override
  State<NewVaultEntryScreen> createState() => _NewVaultEntryScreenState();
}

class _NewVaultEntryScreenState extends State<NewVaultEntryScreen> with VaultAction {
  final _title = TextEditingController();
  final _text = TextEditingController();
  bool _isFile = false;
  String _kind = 'idea';
  PickedVaultFile? _file;

  /// The largest entry the server takes; null until known (the server then says so itself).
  int? _max;
  bool _asked = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_asked) return;
    _asked = true;
    _loadLimit();
  }

  Future<void> _loadLimit() async {
    try {
      final max = await AgoraScope.of(context).features.vault.maxContentBytes();
      if (mounted) setState(() => _max = max);
    } on Object {
      // Not needed to write: a larger entry is refused when it is saved.
    }
  }

  @override
  void dispose() {
    _title.dispose();
    _text.dispose();
    super.dispose();
  }

  void _checkSize(int size) {
    final max = _max;
    if (max != null && size > max) {
      throw VaultProblem('That is ${formatSize(size)}; the vault takes up to ${formatSize(max)}. '
        'Split it, or save a smaller version.');
    }
  }

  Future<void> _pick() => act(() async {
    final f = await VaultFiles.instance.pick();
    if (f == null) return null;
    if (f.size == 0) throw const VaultProblem('Choose a file that is not empty.');
    _checkSize(f.size);
    if (mounted) setState(() => _file = f);
    return null;
  });

  Future<void> _save() => act(() async {
    final vault = AgoraScope.of(context).features.vault;
    final file = _file;
    final Uint8List content;
    Json? meta;
    if (_isFile) {
      if (file == null) throw const VaultProblem('Choose a file first.');
      content = await file.read();
      if (content.isEmpty) throw const VaultProblem('Choose a file that is not empty.');
      meta = {'file': VaultFileInfo(name: safeFileName(file.name), type: file.type, size: content.length).toJson()};
    } else {
      if (_text.text.trim().isEmpty) throw const VaultProblem('Write something first.');
      content = utf8.encode(_text.text);
    }
    _checkSize(content.length);
    final title = _title.text.trim();
    final enc = await encryptEntry(content, widget.identity.publicKeyB64, meta: meta,
      title: title.isEmpty ? null : title, kind: _isFile ? 'file' : _kind);
    try {
      final made = await vault.create(enc.body);
      if (mounted) {
        Navigator.pop(context, made.timestamp == null
          ? 'Encrypted and saved. The time stamp follows in a few minutes.' : 'Encrypted, saved and time-stamped.');
      }
    } on AgoraApiException catch (e) {
      if (e.statusCode == 413) throw const VaultProblem('That is too large for the vault.');
      rethrow;
    }
    return null;
  });

  bool get _started => _text.text.trim().isNotEmpty || _title.text.trim().isNotEmpty || _file != null;

  @override
  Widget build(BuildContext context) => PopScope(canPop: false, onPopInvokedWithResult: (popped, _) async {
    if (popped || busy) return;
    final nav = Navigator.of(context);
    if (!_started || await confirmAndRun(context, title: 'Leave without saving?', body: 'What you wrote is not kept anywhere.',
        action: 'Leave', cancel: 'Keep writing', danger: true, run: () async {})) {
      nav.pop();
    }
  }, child: Scaffold(
    appBar: AppBar(title: const Text('New vault entry')),
    body: ListView(padding: const EdgeInsets.symmetric(vertical: 8), children: [
      Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: SegmentedButton<bool>(
        segments: const [ButtonSegment(value: false, label: Text('Note')), ButtonSegment(value: true, label: Text('File'))],
        selected: {_isFile},
        onSelectionChanged: busy ? null : (v) => setState(() { _isFile = v.single; problem = null; }))),
      Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: VaultCover(child: TextField(controller: _title, maxLength: _titleMax,
        decoration: const InputDecoration(labelText: 'Title (encrypted)', counterText: '')))),
      if (!_isFile) ...[
        Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: VaultCover(child: TextField(controller: _text, minLines: 6, maxLines: 14,
          decoration: const InputDecoration(labelText: 'Idea (encrypted)', alignLabelWithHint: true)))),
        Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 8), child: DropdownButtonFormField<String>(isExpanded: true,
          initialValue: _kind, decoration: const InputDecoration(labelText: 'Kind'),
          items: [for (final k in vaultKinds.entries) if (k.key != 'file') DropdownMenuItem(value: k.key, child: Text(k.value))],
          onChanged: (v) => _kind = v ?? _kind)),
      ] else ...[
        ActionRow(title: Text(_file?.name ?? 'No file chosen'),
          subtitle: _file == null ? null : Text(formatSize(_file!.size)),
          actions: [OutlinedButton(onPressed: busy ? null : _pick, child: Text(_file == null ? 'Choose a file' : 'Change'))]),
        HelpText('${_max == null ? '' : 'Up to ${formatSize(_max!)}. '}Keep your own copy too: the vault is not a backup.'),
      ],
      ...feedback,
      const HelpText('The title, the text and the file name are encrypted on this phone. '
        'Agora sees the kind, the size and the time.'),
      VaultButton('Encrypt and save', busy: busy, working: 'Encrypting…', onPressed: _save),
    ])));
}
