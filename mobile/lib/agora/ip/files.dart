/// Choosing a file and handing one back, behind one small interface so tests use fakes.
library;

import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/foundation.dart';
import 'package:share_plus/share_plus.dart';

/// A file the member chose. It is read from the phone piece by piece; nothing here sends it anywhere.
class PickedFile {
  const PickedFile({required this.name, required this.size, required this.open, this.path});

  PickedFile.bytes(this.name, Uint8List data, {this.path}) : size = data.length, open = (() => Stream.value(data));

  /// Where the file picker put it on this phone, when known.
  final String? path;

  /// Removes the picker's copy from the app's cache. Call once the file is no longer read.
  Future<void> discard() => discardPickedCopy(path);

  final String name;
  final int size;
  final Stream<List<int>> Function() open;

  Future<Uint8List> readAll() async {
    final out = BytesBuilder(copy: false);
    await for (final part in open()) {
      out.add(part);
    }
    return out.takeBytes();
  }
}

/// Deletes one copy the picker made in the app's cache. Only that file: `FilePicker.clearTemporaryFiles` would also
/// take files the chat is still uploading. The member's own file is never touched: on phones the picker hands out a
/// copy, and only paths inside its cache folders are deleted.
Future<void> discardPickedCopy(String? path) async {
  if (path == null || !isPickerCopy(path, defaultTargetPlatform)) return;
  try {
    await File(path).delete();
  } on FileSystemException {
    // Already gone, or the phone cleared its cache first.
  }
}

bool isPickerCopy(String path, TargetPlatform platform) => !path.split('/').contains('..') && switch (platform) {
  TargetPlatform.android => path.contains('/cache/file_picker/'),
  TargetPlatform.iOS => path.contains('/Containers/Data/Application/') && path.contains('/tmp/'),
  _ => false,
};

class IpFiles {
  const IpFiles();

  Future<PickedFile?> pick() async {
    final f = await FilePicker.pickFile();
    if (f == null) return null;
    final path = f.xFile.path;
    return PickedFile(name: f.name, size: await f.length() ?? 0, open: f.readAsByteStream,
      path: path.isEmpty ? null : path);
  }

  /// Hands a file to the phone's share sheet (save to Files, mail, ...). False when the member closed it.
  Future<bool> share(String name, List<int> bytes, {String mimeType = 'application/json'}) async {
    final result = await SharePlus.instance.share(ShareParams(
      files: [XFile.fromData(Uint8List.fromList(bytes), mimeType: mimeType, name: name)],
      fileNameOverrides: [name]));
    return result.status != ShareResultStatus.dismissed;
  }

  Future<bool> shareText(String name, String text, {String mimeType = 'text/plain'}) =>
    share(name, utf8.encode(text), mimeType: mimeType);

  Future<bool> shareJson(String name, Object? json) =>
    shareText(name, const JsonEncoder.withIndent('  ').convert(json), mimeType: 'application/json');
}

/// Replaced in tests.
IpFiles ipFiles = const IpFiles();
