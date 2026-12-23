import 'package:material_ui/material_ui.dart';

import '../api/avatars.dart' show AvatarSpec;

/// Built avatars: the web's flat art (web/src/components/avatar/AvatarArt.tsx, rank objects from
/// rank/CosmicBadge.tsx) drawn from the same shapes. A test keeps the colours and the part ids in step with the
/// server's catalogue.
const avatarColors = {
  'bg': {'dusk': 0xFF2A2140, 'night': 0xFF16121F, 'violet': 0xFF5B3F8F, 'sunset': 0xFFC2507A, 'ember': 0xFFD9783F,
    'moss': 0xFF3F7A52, 'sky': 0xFF3D5F8F},
  'skin': {'s1': 0xFFF6DCC8, 's2': 0xFFE9BF9A, 's3': 0xFFC98F63, 's4': 0xFFA4693F, 's5': 0xFF7A4A2B,
    's6': 0xFF4F2F1C, 'lilac': 0xFFC9B3F2, 'mint': 0xFFA7E3BD},
  'hair_color': {'black': 0xFF1C1726, 'brown': 0xFF5A3A24, 'auburn': 0xFF8F3F24, 'blond': 0xFFD8B25A,
    'grey': 0xFFA9A3B5, 'violet': 0xFF9B7BD8, 'pink': 0xFFF08BB8, 'green': 0xFF6FCF8F},
  'top_color': {'violet': 0xFF9B7BD8, 'pink': 0xFFF08BB8, 'orange': 0xFFF2A65A, 'green': 0xFF6FCF8F,
    'night': 0xFF2A2140, 'white': 0xFFEFE9F7},
};

const avatarDefault = {'bg': 'dusk', 'cosmos': 'moon', 'skin': 's2', 'hair': 'short', 'hair_color': 'black',
  'eyes': 'dots', 'mouth': 'smile', 'top': 'tee', 'top_color': 'violet', 'extra': 'none'};

/// The shapes this app can draw for each part that is not a colour (`none` draws nothing).
const avatarShapes = {
  'cosmos': {'none', 'moon', 'planet', 'star', 'nebula', 'galaxy'},
  'hair': {'none', 'short', 'buzz', 'long', 'bun', 'curly', 'wrap'},
  'eyes': {'dots', 'happy', 'wink', 'sleepy', 'round_glasses', 'square_glasses'},
  'mouth': {'smile', 'grin', 'flat', 'open', 'smirk'},
  'top': {'tee', 'hoodie', 'collar', 'labcoat', 'sweater'},
  'extra': {'none', 'headphones', 'pencil', 'scarf', 'star_pin', 'orbit_halo'},
};

const _ink = Color(0xFF140F1C), _light = Color(0xFFEFE9F7), _pink = Color(0xFFF08BB8), _orange = Color(0xFFF2A65A),
  _purple = Color(0xFFBB9AF7);
const _w = 1.6;

/// A square avatar. Decorative unless [label] names it.
class AvatarArt extends StatelessWidget {
  const AvatarArt({super.key, required this.spec, this.size = 40, this.label});

  final AvatarSpec spec;
  final double size;
  final String? label;

  @override
  Widget build(BuildContext context) => Semantics(image: label != null, label: label, child: CustomPaint(
    size: Size.square(size), painter: AvatarPainter(spec)));
}

class AvatarPainter extends CustomPainter {
  AvatarPainter(AvatarSpec spec) : spec = {...avatarDefault, ...spec};

  final AvatarSpec spec;

  Color _colour(String slot) =>
    Color(avatarColors[slot]![spec[slot]] ?? avatarColors[slot]![avatarDefault[slot]]!);

  @override
  bool shouldRepaint(AvatarPainter old) => spec.entries.any((e) => old.spec[e.key] != e.value);

  @override
  void paint(Canvas canvas, Size size) {
    canvas.save();
    canvas.clipRect(Offset.zero & size);
    canvas.scale(size.width / 64, size.height / 64);
    final a = _Pen(canvas);
    final skin = _colour('skin'), hair = _colour('hair_color'), top = _colour('top_color');
    canvas.drawRect(const Rect.fromLTWH(0, 0, 64, 64), Paint()..color = _colour('bg'));
    canvas.save();
    canvas.translate(43, 3);
    canvas.scale(0.8);
    _cosmos(a, spec['cosmos']!);
    canvas.restore();
    switch (spec['hair']) {
      case 'long':
        a.path('M18.5 27 C17 12 47 12 45.5 27 L47 47 L39 47 L39 33 L25 33 L25 47 L17 47 Z', fill: hair);
      case 'bun':
        a.circle(32, 12.5, 5.2, fill: hair);
    }
    _top(a, spec['top']!, top);
    a.path('M27.5 39 L27.5 47 C29 48.6 35 48.6 36.5 47 L36.5 39 Z', fill: skin);
    a.circle(32, 29, 13, fill: skin);
    _hairFront(a, spec['hair']!, hair);
    _eyes(a, spec['eyes']!);
    _mouth(a, spec['mouth']!);
    _extra(a, spec['extra']!);
    canvas.restore();
  }

  static void _hairFront(_Pen a, String kind, Color c) {
    switch (kind) {
      case 'short' || 'long' || 'bun':
        a.path('M19 28 C18 14 46 14 45 28 C42.5 23 38 20.5 33 21.5 C29 22.3 23 23 19 28 Z', fill: c);
      case 'buzz':
        a.path('M19.6 25.5 C21 15.5 43 15.5 44.4 25.5 C38 21.6 26 21.6 19.6 25.5 Z', fill: c);
      case 'curly':
        for (final (x, y, r) in const [(20.5, 24.0, 4.0), (24.5, 18.5, 4.4), (31.0, 16.0, 4.8), (37.6, 18.4, 4.4),
            (43.0, 23.6, 4.0), (27.5, 21.5, 3.6), (35.5, 21.5, 3.6)]) {
          a.circle(x, y, r, fill: c);
        }
      case 'wrap':
        a.path('M18.4 30 C16.5 12 47.5 12 45.6 30 C44 25 40 22.5 32 22.5 C24 22.5 20 25 18.4 30 Z', fill: c);
        a.path('M24 16.5 C28 19.5 36 19.5 40 16.5');
    }
  }

  static void _eyes(_Pen a, String kind) {
    void dot(double x) => a.circle(x, 29.5, 1.7, fill: _ink, stroke: null);
    switch (kind) {
      case 'happy':
        a.path('M24.8 30.4 Q27 27.6 29.2 30.4');
        a.path('M34.8 30.4 Q37 27.6 39.2 30.4');
      case 'wink':
        dot(27);
        a.path('M34.8 29.8 L39.2 29.8');
      case 'sleepy':
        a.path('M24.8 29.4 Q27 31.4 29.2 29.4');
        a.path('M34.8 29.4 Q37 31.4 39.2 29.4');
      default:
        dot(27);
        dot(37);
        if (kind == 'round_glasses') {
          a.circle(27, 29.5, 4.3);
          a.circle(37, 29.5, 4.3);
          a.path('M31.3 29.5 L32.7 29.5');
        } else if (kind == 'square_glasses') {
          a.box(22.6, 25.8, 8.6, 7.4, 1.2);
          a.box(32.8, 25.8, 8.6, 7.4, 1.2);
          a.path('M31.2 29 L32.8 29');
        }
    }
  }

  static void _mouth(_Pen a, String kind) {
    switch (kind) {
      case 'grin':
        a.path('M27.4 35 L36.6 35 Q36 40 32 40 Q28 40 27.4 35 Z', fill: _light);
      case 'flat':
        a.path('M28.8 36 L35.2 36');
      case 'open':
        a.oval(32, 36.4, 2.2, 2.6, fill: _ink, stroke: null);
      case 'smirk':
        a.path('M28.6 36.2 Q33 37.6 35.8 34.4');
      default:
        a.path('M28.2 35.2 Q32 38.8 35.8 35.2');
    }
  }

  static void _top(_Pen a, String kind, Color c) {
    if (kind == 'hoodie') a.path('M19 49 C19 41 45 41 45 49 L45 55 L19 55 Z', fill: c);
    a.path('M9 65 C9 51 19 45.5 32 45.5 C45 45.5 55 51 55 65 Z', fill: kind == 'labcoat' ? _light : c);
    switch (kind) {
      case 'hoodie':
        a.path('M24 46.5 C26 51 38 51 40 46.5');
        a.path('M29 50 L28.4 56 M35 50 L35.6 56');
      case 'collar':
        a.path('M25.5 45.8 L32 51.5 L29 54 L24 47.6 Z M38.5 45.8 L32 51.5 L35 54 L40 47.6 Z', fill: _light);
      case 'labcoat':
        a.path('M26 46 L32 56 L38 46 Z', fill: c);
        a.path('M32 56 L32 65');
        a.path('M40 55 L45 55');
      case 'sweater':
        a.path('M25 46.4 C27 49.6 37 49.6 39 46.4');
        for (var x = 14.0; x < 50; x += 3.8) { // the web's dashed line, 1.6 on and 2.2 off
          a.canvas.drawLine(Offset(x, 58), Offset(x + 1.6 > 50 ? 50 : x + 1.6, 58), Paint()
            ..color = _ink..strokeWidth = _w * 0.8);
        }
      default:
        a.path('M26 46 C27.5 49.2 36.5 49.2 38 46');
    }
  }

  static void _extra(_Pen a, String kind) {
    switch (kind) {
      case 'headphones':
        a.path('M17.6 30 C16 10 48 10 46.4 30', width: _w * 2.2);
        a.box(14.6, 26, 5.4, 9, 2.2, fill: _pink);
        a.box(44, 26, 5.4, 9, 2.2, fill: _pink);
      case 'pencil':
        a.canvas.save();
        a.canvas.translate(47, 22);
        a.canvas.rotate(-38 * 3.141592653589793 / 180);
        a.canvas.translate(-47, -22);
        a.box(44.8, 12, 4.4, 16, 0, fill: _orange);
        a.path('M44.8 28 L47 32 L49.2 28 Z', fill: _light);
        a.canvas.restore();
      case 'scarf':
        a.path('M22 45 C26 49.5 38 49.5 42 45 L42.6 48.6 C38 53 26 53 21.4 48.6 Z', fill: _pink);
        a.path('M37 50.5 L39 58 L43 57 L40.4 49.6', fill: _pink);
      case 'star_pin':
        a.path('M42 52 Q42.5 55.5 46 56 Q42.5 56.5 42 60 Q41.5 56.5 38 56 Q41.5 55.5 42 52 Z',
          fill: const Color(0xFFFFE7A8), width: _w * 0.8);
      case 'orbit_halo':
        a.oval(32, 10.5, 11, 3, stroke: _purple, width: _w * 1.2);
    }
  }

  /// The rank objects, in their own 24 x 24 box.
  static void _cosmos(_Pen a, String kind) {
    const w = 1.8;
    void dot(double x, double y, double r, Color c) => a.circle(x, y, r, fill: c, stroke: null);
    final large = kind == 'nebula' || kind == 'galaxy';
    final k = large ? w / 1.15 : w;
    if (large) {
      a.canvas.translate(12, 12);
      a.canvas.scale(1.15);
      a.canvas.translate(-12, -12);
    }
    switch (kind) {
      case 'moon':
        a.path('M14.6 4.4 A8 8 0 1 0 19.7 14.2 A6.4 6.4 0 0 1 14.6 4.4 Z', stroke: _purple, width: k);
        dot(18.6, 5.6, w * 0.62, _pink);
      case 'planet':
        a.circle(12, 12.4, 7.4, stroke: _purple, width: k);
        a.path('M5.4 14.6 C9.5 13.6 14 10.6 17.6 7.4', stroke: _light, width: k);
        a.path('M7.2 17.8 C11.2 16.9 15.6 14.4 19.1 11.4', stroke: _light, width: k);
        dot(19.6, 4.6, w * 0.62, _pink);
      case 'star':
        a.path('M12 3.2 Q13 11 20.8 12 Q13 13 12 20.8 Q11 13 3.2 12 Q11 11 12 3.2 Z', stroke: _light, width: k);
        dot(18.8, 5, w * 0.62, _pink);
      case 'nebula':
        a.path('M7.3 6.6 C9.2 5 11.4 6.4 13.2 5.5 C15.6 4.3 18.8 5 18.9 8.1 C19 10 20.6 10.9 20.2 13.1 C19.7 15.8 '
          '16.6 15.4 15 17 C13 19 9.6 18.6 7.7 17 C5.8 15.4 3.9 14.7 4.2 12 C4.4 9.9 5.4 8.2 7.3 6.6 Z',
          stroke: _purple, width: k);
        a.path('M10 13.4 C9.2 11.2 11 9.6 12.6 10.2 C14 10.8 13.8 12.8 12.4 13', stroke: _light, width: k);
        dot(15.2, 12.9, k * 0.62, _orange);
        dot(11.9, 11.6, k * 0.45, _pink);
      case 'galaxy':
        a.path('M12 12 C12 10.6 13.8 10.4 14.4 11.6 C15.4 13.6 13.2 15.8 10.8 15.2 C7.6 14.4 7 10 9.4 7.8 C12.4 5 '
          '17.6 6.4 18.6 10.6 C19.4 14.2 17.4 17.6 14.6 19.2', stroke: _light, width: k);
        a.path('M9.4 7.8 C8.6 6.2 7.6 5.4 6.6 5', stroke: _purple, width: k);
        a.path('M14.6 19.2 C13.6 19.8 12.6 20 11.6 20', stroke: _purple, width: k);
        dot(12.4, 12.4, k * 0.9, _orange);
        dot(5.4, 6.4, k * 0.45, _pink);
        dot(19.4, 17.8, k * 0.45, _pink);
    }
  }
}

/// Fill first, then the outline, as SVG does. Ink and the one outline weight unless said otherwise.
class _Pen {
  _Pen(this.canvas);

  final Canvas canvas;

  void _draw(void Function(Paint p) shape, Color? fill, Color? stroke, double width) {
    if (fill != null) shape(Paint()..color = fill);
    if (stroke != null) {
      shape(Paint()
        ..style = PaintingStyle.stroke
        ..color = stroke
        ..strokeWidth = width
        ..strokeCap = StrokeCap.round
        ..strokeJoin = StrokeJoin.round);
    }
  }

  void path(String d, {Color? fill, Color? stroke = _ink, double width = _w}) {
    final p = svgPath(d);
    _draw((paint) => canvas.drawPath(p, paint), fill, stroke, width);
  }

  void circle(double x, double y, double r, {Color? fill, Color? stroke = _ink, double width = _w}) =>
    _draw((p) => canvas.drawCircle(Offset(x, y), r, p), fill, stroke, width);

  void oval(double x, double y, double rx, double ry, {Color? fill, Color? stroke = _ink, double width = _w}) =>
    _draw((p) => canvas.drawOval(Rect.fromCenter(center: Offset(x, y), width: rx * 2, height: ry * 2), p),
      fill, stroke, width);

  void box(double x, double y, double w, double h, double r, {Color? fill}) =>
    _draw((p) => canvas.drawRRect(RRect.fromRectAndRadius(Rect.fromLTWH(x, y, w, h), Radius.circular(r)), p),
      fill, _ink, _w);
}

/// The part of SVG path syntax the art uses: absolute M, L, C, Q, A and Z, each command with its letter.
Path svgPath(String d) {
  final path = Path();
  for (final m in RegExp(r'([MLCQAZ])([^MLCQAZ]*)').allMatches(d)) {
    final n = [for (final t in m[2]!.trim().split(RegExp(r'[\s,]+'))) if (t.isNotEmpty) double.parse(t)];
    switch (m[1]) {
      case 'M': path.moveTo(n[0], n[1]);
      case 'L': path.lineTo(n[0], n[1]);
      case 'C': path.cubicTo(n[0], n[1], n[2], n[3], n[4], n[5]);
      case 'Q': path.quadraticBezierTo(n[0], n[1], n[2], n[3]);
      case 'A': path.arcToPoint(Offset(n[5], n[6]), radius: Radius.elliptical(n[0], n[1]), rotation: n[2],
        largeArc: n[3] == 1, clockwise: n[4] == 1);
      case 'Z': path.close();
    }
  }
  return path;
}
