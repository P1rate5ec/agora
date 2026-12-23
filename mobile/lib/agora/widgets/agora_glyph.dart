import 'package:material_ui/material_ui.dart';

import '../glyphs.dart';

/// An Agora icon: one Material icon from the shared glyph map
/// (infra/branding/glyphs.json -> lib/agora/glyphs.dart), in the surrounding
/// icon colour. Drop-in for an [Icon]: it reads [IconTheme] for size and
/// colour, so NavigationBar's selected/unselected colours and ListTile's
/// leading colour apply.
///
/// Filled rounded by default; [outlined] gives the outline form (unselected
/// navigation destinations). Decorative by default (the destination or tile
/// already names it). Pass [semanticLabel] when the icon stands for something
/// on its own.
class AgoraGlyph extends StatelessWidget {
  const AgoraGlyph(this.name, {super.key, this.size, this.color, this.semanticLabel, this.outlined = false});

  /// An icon for a web route such as '/discover' (see agoraRouteGlyphs).
  factory AgoraGlyph.route(String route, {Key? key, double? size, Color? color, String? semanticLabel}) =>
    AgoraGlyph(agoraRouteGlyphs[route] ?? 'tool', key: key, size: size, color: color, semanticLabel: semanticLabel);

  /// Name in [agoraGlyphs], e.g. 'seek' (explore).
  final String name;
  final double? size;
  final Color? color;
  final String? semanticLabel;
  final bool outlined;

  @override
  Widget build(BuildContext context) {
    final g = agoraGlyphs[name];
    assert(g != null, 'unknown Agora glyph: $name');
    final data = g == null ? Icons.circle_outlined : (outlined ? g.outlined : g.icon);
    final icon = Icon(data, size: size, color: color);
    final label = semanticLabel;
    return label == null
      ? ExcludeSemantics(child: icon)
      : Semantics(label: label, child: ExcludeSemantics(child: icon));
  }
}
