import 'package:material_ui/material_ui.dart';

import '../api/reputation.dart' show rankName, rankParts;
import '../theme.dart' show AgoraColors;

/// A rank's badge, the same drawing as the web's (web/src/components/rank/CosmicBadge.tsx): each tier is a bigger thing
/// in space (moon, planet, star, nebula, galaxy), and each level adds an orbit ring.
class CosmicBadge extends StatelessWidget {
  const CosmicBadge({super.key, required this.step, this.size = 48, this.label});

  final int step;
  final double size;

  /// Said by a screen reader; the rank's name by default, '' when the name is written beside it.
  final String? label;

  @override
  Widget build(BuildContext context) {
    final c = Theme.of(context).colorScheme, more = Theme.of(context).extension<AgoraColors>();
    final paint = ExcludeSemantics(child: CustomPaint(size: Size.square(size), painter: _BadgePainter(step: step,
      line: c.primary, ink: c.onSurface, pink: more?.pink ?? c.secondary, orange: more?.orange ?? c.tertiary)));
    final said = label ?? rankName(step);
    return said.isEmpty ? paint : Semantics(image: true, label: said, child: paint);
  }
}

class _BadgePainter extends CustomPainter {
  const _BadgePainter({required this.step, required this.line, required this.ink, required this.pink,
    required this.orange});

  final int step;
  final Color line, ink, pink, orange;

  @override
  void paint(Canvas canvas, Size size) {
    final (tier, level) = rankParts(step);
    canvas.scale(size.width / 48);
    final rings = Paint()..style = PaintingStyle.stroke..strokeWidth = 1.1..color = line.withValues(alpha: 0.75);
    for (var i = 0; i < level; i++) {
      canvas.drawCircle(const Offset(24, 24), 15 + i * 2.2, rings);
    }
    canvas..translate(24, 24)..scale(tier >= 3 ? 1.288 : 1.12)..translate(-12, -12);
    Paint stroke(Color c) => Paint()..style = PaintingStyle.stroke..color = c..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round..strokeWidth = tier >= 3 ? 1.48 : 1.7;
    void dot(double x, double y, double r, Color c) => canvas.drawCircle(Offset(x, y), r, Paint()..color = c);
    switch (tier) {
      case 0: // a crescent moon with a small star
        canvas.drawPath(Path()..moveTo(14.6, 4.4)
          ..arcToPoint(const Offset(19.7, 14.2), radius: const Radius.circular(8), largeArc: true, clockwise: false)
          ..arcToPoint(const Offset(14.6, 4.4), radius: const Radius.circular(6.4)), stroke(line));
        dot(18.6, 5.6, 1.05, pink);
      case 1: // a planet with two bands and a moon
        canvas.drawCircle(const Offset(12, 12.4), 7.4, stroke(line));
        canvas.drawPath(Path()..moveTo(5.4, 14.6)..cubicTo(9.5, 13.6, 14, 10.6, 17.6, 7.4), stroke(ink));
        canvas.drawPath(Path()..moveTo(7.2, 17.8)..cubicTo(11.2, 16.9, 15.6, 14.4, 19.1, 11.4), stroke(ink));
        dot(19.6, 4.6, 1.05, pink);
      case 2: // a star
        canvas.drawPath(Path()..moveTo(12, 3.2)..quadraticBezierTo(13, 11, 20.8, 12)..quadraticBezierTo(13, 13, 12, 20.8)
          ..quadraticBezierTo(11, 13, 3.2, 12)..quadraticBezierTo(11, 11, 12, 3.2)..close(), stroke(ink));
        dot(18.8, 5, 1.05, pink);
      case 3: // a nebula with a glowing core
        canvas.drawPath(Path()..moveTo(7.3, 6.6)..cubicTo(9.2, 5, 11.4, 6.4, 13.2, 5.5)
          ..cubicTo(15.6, 4.3, 18.8, 5, 18.9, 8.1)..cubicTo(19, 10, 20.6, 10.9, 20.2, 13.1)
          ..cubicTo(19.7, 15.8, 16.6, 15.4, 15, 17)..cubicTo(13, 19, 9.6, 18.6, 7.7, 17)
          ..cubicTo(5.8, 15.4, 3.9, 14.7, 4.2, 12)..cubicTo(4.4, 9.9, 5.4, 8.2, 7.3, 6.6)..close(), stroke(line));
        canvas.drawPath(Path()..moveTo(10, 13.4)..cubicTo(9.2, 11.2, 11, 9.6, 12.6, 10.2)
          ..cubicTo(14, 10.8, 13.8, 12.8, 12.4, 13), stroke(ink));
        dot(15.2, 12.9, 0.92, orange);
        dot(11.9, 11.6, 0.66, pink);
      default: // a galaxy
        canvas.drawPath(Path()..moveTo(12, 12)..cubicTo(12, 10.6, 13.8, 10.4, 14.4, 11.6)
          ..cubicTo(15.4, 13.6, 13.2, 15.8, 10.8, 15.2)..cubicTo(7.6, 14.4, 7, 10, 9.4, 7.8)
          ..cubicTo(12.4, 5, 17.6, 6.4, 18.6, 10.6)..cubicTo(19.4, 14.2, 17.4, 17.6, 14.6, 19.2), stroke(ink));
        canvas.drawPath(Path()..moveTo(9.4, 7.8)..cubicTo(8.6, 6.2, 7.6, 5.4, 6.6, 5), stroke(line));
        canvas.drawPath(Path()..moveTo(14.6, 19.2)..cubicTo(13.6, 19.8, 12.6, 20, 11.6, 20), stroke(line));
        dot(12.4, 12.4, 1.33, orange);
        dot(5.4, 6.4, 0.66, pink);
        dot(19.4, 17.8, 0.66, pink);
    }
  }

  @override
  bool shouldRepaint(_BadgePainter old) => old.step != step || old.line != line || old.ink != ink
    || old.pink != pink || old.orange != orange;
}
