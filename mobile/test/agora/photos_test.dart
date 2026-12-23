import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:checks/checks.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:image/image.dart' as img;
import 'package:zulip/agora/photos/photos.dart';

/// Noise does not compress, so its files are as large as they get.
img.Image noise(int w, int h) {
  final image = img.Image(width: w, height: h);
  var x = 12345;
  for (final p in image) {
    x = (x * 1103515245 + 12345) & 0x7fffffff;
    p.setRgb(x >> 7 & 255, x >> 12 & 255, x >> 17 & 255);
  }
  return image;
}

Uint8List gif(int w, int h, {int frames = 2}) {
  final image = noise(w, h);
  for (var i = 1; i < frames; i++) {
    image.addFrame(img.Image.from(noise(w, h), noAnimation: true));
  }
  return img.encodeGif(image);
}

Future<(int, int)> sizeOf(Uint8List b) async {
  final image = (await (await ui.instantiateImageCodec(b)).getNextFrame()).image;
  return (image.width, image.height);
}

/// Photos are made to fit the API's 1 MiB on the phone, and what happens to an animated one is never a surprise.
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('a photo that fits is sent exactly as it is', () async {
    final bytes = img.encodeJpg(noise(200, 100));
    final r = await readyPhoto((name: 'a.jpg', bytes: bytes));
    check(r.photo.bytes).identicalTo(bytes);
    check(r.note).isNull();
  });

  test('a large photo becomes a JPEG under the limit, same shape', () async {
    final bytes = img.encodePng(noise(2600, 1300));
    check(bytes.length).isGreaterThan(photoBudget);
    final r = await readyPhoto((name: 'holiday.pic.png', bytes: bytes));
    check(r.photo.bytes.length).isLessOrEqual(photoBudget);
    check(photoKind(r.photo.bytes)).equals(PhotoKind.jpeg);
    check(r.photo.name).equals('holiday.pic.jpg');
    final (w, h) = await sizeOf(r.photo.bytes);
    check(w).isLessOrEqual(2048);
    check((w / h - 2).abs()).isLessThan(0.02);
  });

  test('a photo held sideways stays upright', () async {
    final image = noise(2400, 1200)..exif.imageIfd.orientation = 6;
    final r = await readyPhoto((name: 'a.jpg', bytes: img.encodeJpg(image, quality: 95)));
    final (w, h) = await sizeOf(r.photo.bytes);
    check(h).isGreaterThan(w);
    check(img.decodeJpgExif(r.photo.bytes)?.imageIfd.orientation).isNull(); // and nothing else rides along
  });

  test('small in bytes but with too many pixels for the server: made smaller too', () async {
    final bytes = img.encodePng(img.Image(width: 5000, height: 4000));
    check(bytes.length).isLessThan(photoBudget);
    final r = await readyPhoto((name: 'a.png', bytes: bytes), maxPixels: 16000000, maxSide: 1024);
    check(await sizeOf(r.photo.bytes)).equals((1024, 819));
  });

  test('see-through parts turn white, not black', () async {
    final image = noise(1200, 1200).convert(numChannels: 4);
    for (final p in image) {
      if (p.x < 600) p.setRgba(0, 0, 0, 0);
    }
    final r = await readyPhoto((name: 'a.png', bytes: img.encodePng(image)));
    final out = img.decodeJpg(r.photo.bytes)!;
    check(out.getPixel(50, 50).r).isGreaterThan(245);
  });

  test('an animated GIF for the feed is kept moving, or refused with the reason; never quietly made still', () async {
    final small = gif(60, 60);
    final kept = await readyPhoto((name: 'a.gif', bytes: small), animates: true);
    check(kept.photo.bytes).identicalTo(small);
    check(kept.note).isNull();
    final large = gif(900, 900);
    check(large.length).isGreaterThan(photoBudget);
    await check(readyPhoto((name: 'b.gif', bytes: large), animates: true)).throws<PhotoProblem>(
      (e) => e.has((e) => e.message, 'message').contains('would stop it moving'));
  });

  test('where a picture is a still, an animated GIF says so, large or small', () async {
    for (final size in [60, 900]) {
      final r = await readyPhoto((name: 'a.gif', bytes: gif(size, size)));
      check(r.note).isNotNull().contains('Only its first frame');
      check(r.photo.bytes.length).isLessOrEqual(photoBudget);
    }
    check((await readyPhoto((name: 'a.gif', bytes: gif(60, 60, frames: 1)))).note).isNull();
  });

  test('a file the phone cannot read is refused', () async {
    await check(readyPhoto((name: 'a.heic', bytes: Uint8List.fromList([1, 2, 3])))).throws<PhotoProblem>();
  });
}
