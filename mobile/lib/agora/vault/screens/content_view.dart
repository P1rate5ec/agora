import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../../theme.dart';
import '../vault_content.dart';
import '../vault_files.dart';
import '../vault_ui.dart';

/// Whose copy this is: the reader's name and the share's code.
class VaultMark {
  const VaultMark({required this.name, required this.watermarkId});

  final String name;
  final String watermarkId;

  String get code => markCode(watermarkId);
}

/// Decrypted content on screen. With [mark] it is someone else's: the reader's name and the share's code are tiled over
/// it and it cannot be selected. That is a reminder, not a lock (a screenshot always works), and the text says so.
/// File types the phone cannot show are offered as a copy; whoever shared one was told that before sharing.
class ContentView extends StatefulWidget {
  const ContentView({super.key, required this.content, this.mark});

  final OpenedContent content;
  final VaultMark? mark;

  @override
  State<ContentView> createState() => _ContentViewState();
}

class _ContentViewState extends State<ContentView> with VaultAction, WidgetsBindingObserver {
  /// The app is not in front: its picture in the list of recent apps must not show the content.
  bool _covered = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) =>
    setState(() => _covered = state != AppLifecycleState.resumed);

  Future<void> _save() => act(() async =>
    await VaultFiles.instance.save(saveName(widget.content.meta), widget.content.bytes) ? 'Saved.' : null);

  @override
  Widget build(BuildContext context) {
    final c = widget.content;
    final file = c.meta.file;
    final mark = widget.mark;
    final kind = previewOf(file, c.bytes);
    final body = switch (kind) {
      VaultPreview.text => mark == null ? SelectableText(contentText(c)) : Text(contentText(c)),
      VaultPreview.picture => Image.memory(c.bytes, cacheWidth: 2048, gaplessPlayback: true,
        semanticLabel: c.meta.title.isEmpty ? file!.name : c.meta.title,
        errorBuilder: (_, _, _) => const Text('This picture is damaged and cannot be shown.')),
      VaultPreview.none => Text('This type of file cannot be shown here.'
        '${mark == null ? '' : ' Save a copy to open it on your phone.'}'),
    };
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (file != null) Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
        child: Text('${file.name} · ${formatSize(c.bytes.length)}', style: Theme.of(context).textTheme.bodySmall)),
      if (!c.matchesSeal) const VaultNote(kind: VaultNoteKind.problem,
        'This content does not match the value that was time-stamped. Do not rely on its time stamp.'),
      Visibility(visible: !_covered, maintainState: true, maintainAnimation: true, maintainSize: true, child: Stack(children: [
        ConstrainedBox(constraints: BoxConstraints(minHeight: mark == null ? 64 : 160, minWidth: double.infinity),
          child: Padding(padding: const EdgeInsets.all(16), child: body)),
        if (mark != null) Positioned.fill(child: IgnorePointer(child: ExcludeSemantics(child: ClipRect(
          child: CustomPaint(painter: _MarkPainter('${mark.name} · ${mark.code}',
            Theme.of(context).colorScheme.onSurface.withValues(alpha: 0.13))))))),
      ])),
      if (mark != null) Padding(padding: const EdgeInsets.fromLTRB(16, 0, 16, 8), child: Text(
        'View-only for ${mark.name}, marked with the code ${mark.code}. The marking discourages passing it on; '
        'it cannot prevent it.', style: Theme.of(context).textTheme.bodySmall)),
      ...feedback,
      if (mark == null || kind == VaultPreview.none)
        VaultButton('Save a copy', busy: busy, primary: false, onPressed: _save),
    ]);
  }
}

class _MarkPainter extends CustomPainter {
  const _MarkPainter(this.text, this.color);

  final String text;
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final p = TextPainter(text: TextSpan(text: text, style: TextStyle(
        fontSize: 14, color: color, fontFamily: AgoraBrand.fontFamily, fontFamilyFallback: AgoraBrand.fontFallback)),
      textDirection: TextDirection.ltr, maxLines: 1, ellipsis: '…')..layout(maxWidth: 260);
    final dx = p.width + 32, dy = p.height + 40;
    canvas.save();
    canvas.rotate(-math.pi / 9);
    // The turned grid must also cover the corners.
    for (var y = 0.0, row = 0; y < size.height * 1.1 + size.width; y += dy, row++) {
      for (var x = -size.height * 0.4 - (row.isOdd ? dx / 2 : 0); x < size.width * 1.1; x += dx) {
        p.paint(canvas, Offset(x, y));
      }
    }
    canvas.restore();
    p.dispose();
  }

  @override
  bool shouldRepaint(_MarkPainter old) => old.text != text || old.color != color;
}
