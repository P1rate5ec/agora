/// Photos from the phone, made ready for Agora: chosen with the system picker, then small enough for the API.
library;

import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart' show compute;
import 'package:image/image.dart' as img;
import 'package:image_picker/image_picker.dart';

/// The API takes request bodies up to 1 MiB (services/agora/core/config.py `max_body_bytes`). The photo leaves room
/// in it for its description and the form around both.
const photoBudget = 1024 * 1024 - 64 * 1024;

/// A photo chosen on the phone.
typedef PickedPhoto = ({String name, Uint8List bytes});

/// Why a chosen photo cannot be sent, in words for the member.
class PhotoProblem implements Exception {
  const PhotoProblem(this.message);

  final String message;

  @override
  String toString() => message;
}

const unreadablePhoto = PhotoProblem('Only JPEG, PNG, WebP or GIF photos can be attached.');

/// Opens the phone's own photo picker (the app never sees photos that were not chosen). Replaced in tests.
Future<List<PickedPhoto>> Function(int limit) pickPhotos = _pickPhotos;

/// The originals, on purpose: the picker's own resizing turns an animated GIF into a still on Android without saying
/// so, and cannot promise a size. [readyPhoto] does both.
Future<List<PickedPhoto>> _pickPhotos(int limit) async {
  final picker = ImagePicker();
  final files = limit < 2 ? [?await picker.pickImage(source: ImageSource.gallery, requestFullMetadata: false)]
    : await picker.pickMultiImage(limit: limit, requestFullMetadata: false);
  return [for (final f in files) (name: f.name, bytes: await f.readAsBytes())];
}

enum PhotoKind { jpeg, png, gif, webp }

/// Told by its first bytes, never its name; null: not one the API takes.
PhotoKind? photoKind(Uint8List b) {
  bool at(int i, List<int> want) {
    if (b.length < i + want.length) return false;
    for (var k = 0; k < want.length; k++) {
      if (b[i + k] != want[k]) return false;
    }
    return true;
  }
  if (at(0, [0xFF, 0xD8])) return PhotoKind.jpeg;
  if (at(0, [0x89, 0x50, 0x4E, 0x47])) return PhotoKind.png;
  if (at(0, [0x47, 0x49, 0x46, 0x38])) return PhotoKind.gif;
  if (at(0, [0x52, 0x49, 0x46, 0x46]) && at(8, [0x57, 0x45, 0x42, 0x50])) return PhotoKind.webp;
  return null;
}

/// What the file says about itself: how many pictures it holds, and their size.
({int frames, int pixels}) _header(PhotoKind kind, Uint8List b) {
  try {
    final i = switch (kind) {
      PhotoKind.jpeg => img.JpegDecoder(), PhotoKind.png => img.PngDecoder(),
      PhotoKind.gif => img.GifDecoder(), PhotoKind.webp => img.WebPDecoder(),
    }.startDecode(b);
    if (i != null) return (frames: i.numFrames, pixels: i.width * i.height);
  } catch (_) {
    // A damaged file: the server has the last word on it.
  }
  return (frames: 1, pixels: 0);
}

/// [photo] as it can be uploaded: unchanged when it is already small enough, otherwise a smaller JPEG (which also
/// leaves its location and camera details behind; the server removes them from every photo anyway).
///
/// An animated GIF keeps moving on the feed, and shrinking it here would stop it: with [animates], one over the limit
/// is refused with the reason. Everywhere else, and for other animated formats, the first picture is what is kept,
/// and the note in the answer says so. Throws [PhotoProblem].
Future<({PickedPhoto photo, String? note})> readyPhoto(PickedPhoto photo,
    {bool animates = false, int maxPixels = 40000000, int maxSide = 2048}) async {
  final kind = photoKind(photo.bytes);
  final header = kind == null ? null : _header(kind, photo.bytes);
  final moving = (header?.frames ?? 1) > 1;
  final keepsMoving = moving && animates && kind == PhotoKind.gif;
  final fits = photo.bytes.length <= photoBudget && (header?.pixels ?? 0) <= maxPixels;
  if (keepsMoving && !fits) {
    throw const PhotoProblem('This GIF is animated and larger than the 1 MB Agora takes. Making it smaller here would '
      'stop it moving, so choose a smaller GIF or a still photo.');
  }
  final note = !moving || keepsMoving ? null
    : 'This picture is animated. Only its first frame is ${animates ? 'posted' : 'shown'}, as a still picture.';
  if (kind != null && fits) return (photo: photo, note: note);
  return (photo: await _smaller(photo, maxSide), note: note);
}

/// Decoded by the phone itself (so also HEIC, where the phone can read it), turned upright, on white.
Future<PickedPhoto> _smaller(PickedPhoto photo, int maxSide) async {
  for (final side in {maxSide, maxSide * 3 ~/ 4, maxSide ~/ 2, maxSide ~/ 4}) {
    final Uint8List rgba;
    final int width, height;
    try {
      final buffer = await ui.ImmutableBuffer.fromUint8List(photo.bytes);
      final codec = await ui.instantiateImageCodecWithSize(buffer, getTargetSize: (w, h) {
        final longest = w > h ? w : h;
        return longest <= side ? ui.TargetImageSize(width: w, height: h)
          : w >= h ? ui.TargetImageSize(width: side) : ui.TargetImageSize(height: side);
      });
      final image = (await codec.getNextFrame()).image;
      codec.dispose();
      width = image.width;
      height = image.height;
      final data = await image.toByteData(format: ui.ImageByteFormat.rawStraightRgba);
      image.dispose();
      rgba = data!.buffer.asUint8List();
    } catch (_) {
      throw unreadablePhoto;
    }
    final jpeg = await compute(_jpeg, (rgba: rgba, width: width, height: height));
    if (jpeg != null) return (name: '${photo.name.replaceFirst(RegExp(r'\.[^.]*$'), '')}.jpg', bytes: jpeg);
  }
  throw const PhotoProblem('This photo could not be made small enough. Choose another one.');
}

/// The best of three qualities that fits, or null.
Uint8List? _jpeg(({Uint8List rgba, int width, int height}) p) {
  final b = p.rgba;
  for (var i = 0; i < b.length; i += 4) {
    final a = b[i + 3];
    if (a == 255) continue;
    for (var c = i; c < i + 3; c++) {
      b[c] = (b[c] * a + 255 * (255 - a)) ~/ 255;
    }
    b[i + 3] = 255;
  }
  final image = img.Image.fromBytes(width: p.width, height: p.height, bytes: b.buffer, bytesOffset: b.offsetInBytes,
    numChannels: 4);
  for (final quality in const [88, 78, 66]) {
    final out = img.encodeJpg(image, quality: quality);
    if (out.length <= photoBudget) return out;
  }
  return null;
}
