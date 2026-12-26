import 'dart:typed_data';

import 'package:crypto/crypto.dart' show sha256;
import 'package:file_picker/file_picker.dart';
import 'package:image_picker/image_picker.dart' show XFile;
import 'package:material_ui/material_ui.dart';

import '../ip/files.dart' show discardPickedCopy;
import '../widgets/agora_glyph.dart';
import '../widgets/parts.dart';
import 'kit.dart';

/// Lets the member choose files on this phone. Replaced in tests.
@visibleForTesting
Future<List<XFile>> Function() pickMoneyFiles = () async =>
  [for (final f in await FilePicker.pickFiles()) f.xFile];

/// Lets the member choose where to keep a file; false when they back out. Replaced in tests.
@visibleForTesting
Future<bool> Function(String name, Uint8List bytes) saveMoneyFile = (name, bytes) async =>
  await FilePicker.saveFile(fileName: name, bytes: bytes) != null;

Future<bool> keepFile(String name, Uint8List bytes) => saveMoneyFile(name, bytes);

/// A chosen file: only its fingerprint (SHA-256) ever leaves the phone.
typedef FilePrint = ({String name, String hash});

Future<List<FilePrint>> _choose() async {
  final files = await pickMoneyFiles();
  try {
    return [for (final f in files) (name: f.name, hash: (await sha256.bind(f.openRead()).first).toString())];
  } finally {
    // Only the fingerprint is used; the copy in the app's cache is not kept.
    for (final f in files) {
      await discardPickedCopy(f.path);
    }
  }
}

/// Chooses files and shows their fingerprints, made on this phone. The files are not sent.
class FilePrints extends StatefulWidget {
  const FilePrints({super.key, required this.value, required this.onChanged, this.label = 'Files (optional)'});

  final List<FilePrint> value;
  final ValueChanged<List<FilePrint>> onChanged;
  final String label;

  @override
  State<FilePrints> createState() => _FilePrintsState();
}

class _FilePrintsState extends State<FilePrints> {
  bool _busy = false;
  bool _failed = false;

  Future<void> _add() async {
    setState(() { _busy = true; _failed = false; });
    try {
      final have = {for (final f in widget.value) f.hash};
      final more = [for (final f in await _choose()) if (have.add(f.hash)) f];
      if (mounted && more.isNotEmpty) widget.onChanged([...widget.value, ...more]);
    } catch (_) {
      _failed = true;
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
    Text(widget.label),
    const Quiet('The files stay on this phone. Only their fingerprints are kept with the deal, so everyone can later '
      'prove which files were meant. Send the files themselves in your chat.', top: 4),
    for (final f in widget.value) Row(children: [
      Expanded(child: Text(f.name)),
      IconButton(tooltip: 'Remove ${f.name}', icon: const AgoraGlyph('clean'),
        onPressed: () => widget.onChanged([for (final x in widget.value) if (x.hash != f.hash) x])),
    ]),
    if (_failed) const ProblemText('This file could not be read. Try another one.'),
    OutlinedButton(onPressed: _busy ? null : _add, child: Text(_busy ? 'Reading…' : 'Choose files')),
  ]);
}

/// Fingerprints on record, and a way to check a file somebody sent against them.
class PrintsOnRecord extends StatefulWidget {
  const PrintsOnRecord(this.hashes, {super.key});

  final List<String> hashes;

  @override
  State<PrintsOnRecord> createState() => _PrintsOnRecordState();
}

class _PrintsOnRecordState extends State<PrintsOnRecord> {
  String? _said;

  Future<void> _check() async {
    String said;
    try {
      final files = await _choose();
      if (files.isEmpty) return;
      said = [for (final f in files) widget.hashes.contains(f.hash)
        ? '${f.name} is one of these files.' : '${f.name} is not one of these files.'].join('\n');
    } catch (_) {
      said = 'This file could not be read. Try again.';
    }
    if (mounted) setState(() => _said = said);
  }

  @override
  Widget build(BuildContext context) {
    final n = widget.hashes.length;
    if (n == 0) return const SizedBox.shrink();
    return Theme(data: Theme.of(context).copyWith(dividerColor: Colors.transparent), child: ExpansionTile(
      tilePadding: EdgeInsets.zero, childrenPadding: const EdgeInsets.only(bottom: 8),
      expandedCrossAxisAlignment: CrossAxisAlignment.start,
      title: Text(n == 1 ? '1 file fingerprint' : '$n file fingerprints',
        style: Theme.of(context).textTheme.bodyMedium),
      children: [
        for (final h in widget.hashes) ReadText(h),
        OutlinedButton(onPressed: _check, child: const Text('Check a file you received')),
        if (_said case final String said) Padding(padding: const EdgeInsets.only(top: 8),
          child: Semantics(liveRegion: true, child: Text(said))),
      ]));
  }
}
