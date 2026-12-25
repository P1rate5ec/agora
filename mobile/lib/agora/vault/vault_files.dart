import 'dart:convert';
import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/services.dart' show PlatformException;
import 'package:mime/mime.dart' show lookupMimeType;

import 'vault_problem.dart';

/// A file chosen on the phone, read only when asked for.
class PickedVaultFile {
  const PickedVaultFile({required this.name, required this.size, required this.read, this.type = ''});

  final String name;
  final int size;
  final String type;
  final Future<Uint8List> Function() read;
}

/// The phone's own file screens (the app sees only what is chosen). Replaced in tests.
class VaultFiles {
  const VaultFiles();

  static VaultFiles instance = const VaultFiles();

  /// Null when the member backed out.
  Future<PickedVaultFile?> pick() async {
    try {
      final f = await FilePicker.pickFile();
      if (f == null) return null;
      return PickedVaultFile(name: f.name, type: lookupMimeType(f.name) ?? '', read: f.readAsBytes,
        size: await f.length() ?? (await f.readAsBytes()).length);
    } on PlatformException {
      throw const VaultProblem('That file could not be read. Try another one.');
    }
  }

  /// Asks where to save [bytes]; false when the member backed out. Always saved as a plain file, whatever type the
  /// name claims.
  Future<bool> save(String name, Uint8List bytes) async {
    try {
      return await FilePicker.saveFile(fileName: name, bytes: bytes) != null;
    } on PlatformException {
      throw const VaultProblem('The file could not be saved. Check the free space on your phone and try again.');
    }
  }
}

/// A small text file (a key backup or a proof): null when the member backed out.
Future<String?> pickTextFile() async {
  final f = await VaultFiles.instance.pick();
  if (f == null) return null;
  if (f.size > 1000 * 1000) throw const VaultProblem('That is not one of the vault\'s own files.');
  return utf8.decode(await f.read(), allowMalformed: true);
}
