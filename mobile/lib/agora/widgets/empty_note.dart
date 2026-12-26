/// The one look for "nothing here" and "not here", shared by the money, IP and social screens.
library;

import 'package:material_ui/material_ui.dart';

import 'agora_glyph.dart';

/// What a screen says when its module is off.
const unavailableText = "This isn't available yet.";

/// Nothing here: why, and what to do about it. Still pulls to refresh.
class EmptyNote extends StatelessWidget {
  const EmptyNote({super.key, required this.glyph, required this.title, this.text = ''});

  final String glyph;
  final String title;
  final String text;

  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.all(32), child: Column(children: [
    AgoraGlyph(glyph, size: 40, color: Theme.of(context).colorScheme.onSurfaceVariant),
    const SizedBox(height: 12),
    Text(title, textAlign: TextAlign.center, style: Theme.of(context).textTheme.titleMedium),
    if (text.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 6), child: Text(text, textAlign: TextAlign.center)),
  ]));
}

/// A whole page with nothing on it, which can still be pulled to refresh.
Widget emptyPage({required String glyph, required String title, String text = ''}) => ListView(
  physics: const AlwaysScrollableScrollPhysics(), children: [EmptyNote(glyph: glyph, title: title, text: text)]);
