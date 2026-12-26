/// Web addresses in members' plain text, tappable (the web's LinkedText.tsx). Only http and https, only what parses
/// as an address with no user name in it; everything else stays text. Nothing is read as markup.
library;

import 'package:flutter/gestures.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart' show LaunchMode;

import '../../model/binding.dart';

import 'loader.dart' show showAgoraSnack;

/// Stops at spaces, quotes, angle brackets, backticks and invisible direction or zero-width characters.
final _url = RegExp('https?://[^\\s<>"\'`\u200b-\u200f\u202a-\u202e\u2066-\u2069]+', caseSensitive: false);
const _trailing = {'.', ',', ';', ':', '!', '?', '…', '*', '_', '»', '”', '’'};
const _pairs = {')': '(', ']': '[', '}': '{'};

/// The address without the punctuation of the sentence around it; a bracket stays when the address opened it.
/// One pass to count the brackets and one back from the end, so a very long address costs no more than its length.
String _trim(String raw) {
  final spare = {for (final close in _pairs.keys) close: 0}; // closing minus opening
  for (var i = 0; i < raw.length; i++) {
    final c = raw[i];
    if (spare.containsKey(c)) {
      spare[c] = spare[c]! + 1;
    } else {
      for (final p in _pairs.entries) {
        if (p.value == c) spare[p.key] = spare[p.key]! - 1;
      }
    }
  }
  var end = raw.length;
  while (end > 0) {
    final c = raw[end - 1];
    if ((spare[c] ?? 0) > 0) {
      spare[c] = spare[c]! - 1;
    } else if (!_trailing.contains(c)) {
      break;
    }
    end--;
  }
  return raw.substring(0, end);
}

Uri? _safe(String text) {
  final u = Uri.tryParse(text);
  if (u == null || (u.scheme != 'http' && u.scheme != 'https') || u.host.isEmpty || u.userInfo.isNotEmpty) {
    return null;
  }
  return u;
}

/// [text] cut into plain pieces (`uri` null) and addresses.
List<({String text, Uri? uri})> splitLinks(String text) {
  final out = <({String text, Uri? uri})>[];
  var last = 0;
  for (final m in _url.allMatches(text)) {
    final shown = _trim(m[0]!);
    final uri = _safe(shown);
    if (uri == null) continue;
    if (m.start > last) out.add((text: text.substring(last, m.start), uri: null));
    out.add((text: shown, uri: uri));
    last = m.start + shown.length;
  }
  if (last < text.length) out.add((text: text.substring(last), uri: null));
  return out;
}

Future<void> openWebLink(BuildContext context, Uri uri) async {
  var ok = false;
  try {
    ok = await ZulipBinding.instance.launchUrl(uri, mode: LaunchMode.externalApplication);
  } catch (_) {}
  if (!ok && context.mounted) showAgoraSnack(context, 'Could not open the link.');
}

class LinkedText extends StatefulWidget {
  const LinkedText(this.text, {super.key, this.selectable = false});

  final String text;
  final bool selectable;

  @override
  State<LinkedText> createState() => _LinkedTextState();
}

class _LinkedTextState extends State<LinkedText> {
  final List<TapGestureRecognizer> _taps = [];

  void _drop() {
    for (final t in _taps) {
      t.dispose();
    }
    _taps.clear();
  }

  @override
  void dispose() {
    _drop();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    _drop();
    final parts = splitLinks(widget.text);
    if (parts.every((p) => p.uri == null)) {
      return widget.selectable ? SelectableText(widget.text) : Text(widget.text);
    }
    final color = Theme.of(context).colorScheme.primary;
    final link = TextStyle(color: color, decoration: TextDecoration.underline, decorationColor: color);
    final span = TextSpan(children: [
      for (final p in parts)
        if (p.uri case final uri?)
          TextSpan(text: p.text, style: link, semanticsLabel: p.text,
            recognizer: (_taps..add(TapGestureRecognizer()..onTap = () => openWebLink(context, uri))).last)
        else TextSpan(text: p.text),
    ]);
    // Not SelectableText: around text that is one link it leaves a control without a name for a screen reader.
    return widget.selectable ? SelectionArea(child: Text.rich(span)) : Text.rich(span);
  }
}
