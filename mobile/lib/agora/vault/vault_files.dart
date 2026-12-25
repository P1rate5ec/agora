import 'dart:convert';
import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/services.dart' show PlatformException;
import 'package:mime/mime.dart' show lookupMimeType;

import 'vault_problem.dart';

/// The most a picked file may hold; larger than anything the vault takes.
const maxPickedBytes = 100 * 1000 * 1000;

/// A file chosen on the phone. One over [maxPickedBytes] has a [size] but cannot be [read].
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
      final size = await f.length();
      // Read now, so that the copy the phone made for the app can go at once.
      final bytes = size != null && size > maxPickedBytes ? null : await f.readAsBytes();
      return PickedVaultFile(name: f.name, type: lookupMimeType(f.name) ?? '', size: size ?? bytes!.length,
        read: () async => bytes ?? (throw const VaultProblem('That file is larger than anything the vault takes.')));
    } on PlatformException {
      throw const VaultProblem('That file could not be read. Try another one.');
    } finally {
      await clear();
    }
  }

  /// Asks where to save [bytes]; false when the member backed out. Always saved as a plain file, whatever type the
  /// name claims.
  Future<bool> save(String name, Uint8List bytes) async {
    try {
      return await FilePicker.saveFile(fileName: name, bytes: bytes) != null;
    } on PlatformException {
      throw const VaultProblem('The file could not be saved. Check the free space on your phone and try again.');
    } finally {
      await clear();
    }
  }

  /// Deletes the unencrypted copies the phone's file screens leave behind: of a file that was picked, and on an iPhone
  /// also of one that was saved. Never fails: what was picked or saved is fine without it.
  Future<void> clear() async {
    try {
      await FilePicker.clearTemporaryFiles();
    } on Object {
      // Tried again after the next file, and at sign-out.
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
