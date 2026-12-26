import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart' show reportReasons;
import '../features/feature_forms.dart' show reportReasonWords;
import '../services.dart';
import 'agora_glyph.dart';
import 'errors.dart';
import 'loader.dart' show showAgoraSnack;
import 'parts.dart' show ProblemText;

/// One thing a member wrote. [surface] is the server's name for it, `module:key` (services' `reportable.py`);
/// [what] says it in words ("this comment"). Nothing is offered for the reader's own words ([mine]) or without an id.
class ReportPart {
  const ReportPart(this.surface, this.id, this.what, {this.mine = false});

  final String surface;
  final String? id;
  final String what;
  final bool mine;
}

/// "Report" for anything a member wrote, in two taps: the button, then what is wrong with it. The same control as
/// the web's `<ReportContent>`: the server reads the words and their writer itself, so only the id is sent.
/// `test/agora/report_content_test.dart` keeps every item on a phone screen reportable.
class ReportContent extends StatefulWidget {
  ReportContent(String surface, String? id, String what, {bool mine = false, Key? key})
    : this.any([ReportPart(surface, id, what, mine: mine)], key: key);

  /// Several things on one screen: asks which one first.
  const ReportContent.any(this.parts, {super.key});

  final List<ReportPart> parts;

  @override
  State<ReportContent> createState() => _ReportContentState();
}

class _ReportContentState extends State<ReportContent> {
  final Set<String> _sent = {};

  static String _ref(ReportPart p) => '${p.surface}:${p.id}';

  Future<void> _open(List<ReportPart> parts) async {
    final sent = await showModalBottomSheet<String>(context: context, isScrollControlled: true, useSafeArea: true,
      showDragHandle: true, builder: (_) => _Sheet(parts));
    if (sent == null || !mounted) return;
    setState(() => _sent.add(sent));
    showAgoraSnack(context, 'Thanks. Agora’s moderators will look at it.');
  }

  @override
  Widget build(BuildContext context) {
    final parts = [for (final p in widget.parts) if ((p.id ?? '').isNotEmpty && !p.mine) p];
    if (parts.isEmpty) return const SizedBox.shrink();
    final left = [for (final p in parts) if (!_sent.contains(_ref(p))) p];
    return Align(alignment: AlignmentDirectional.centerStart, widthFactor: 1, heightFactor: 1, child: Semantics(
      label: left.isEmpty ? null : 'Report ${parts.length == 1 ? parts.first.what : 'something here'}',
      excludeSemantics: left.isNotEmpty, button: true, enabled: left.isNotEmpty,
      onTap: left.isEmpty ? null : () => _open(left),
      child: TextButton.icon(key: Key('report-${_ref(parts.first)}'), onPressed: left.isEmpty ? null : () => _open(left),
        icon: const AgoraGlyph('report', size: 18), label: Text(left.isEmpty ? 'Reported' : 'Report'))));
  }
}

class _Sheet extends StatefulWidget {
  const _Sheet(this.parts);

  final List<ReportPart> parts;

  @override
  State<_Sheet> createState() => _SheetState();
}

class _SheetState extends State<_Sheet> {
  late ReportPart? _one = widget.parts.length == 1 ? widget.parts.first : null;
  final _details = TextEditingController();
  bool _busy = false;
  String? _problem;

  @override
  void dispose() {
    _details.dispose();
    super.dispose();
  }

  Future<void> _send(String reason) async {
    if (_busy) return;
    final ref = _ReportContentState._ref(_one!);
    setState(() { _busy = true; _problem = null; });
    try {
      await AgoraScope.of(context).agora.report(kind: 'content', targetId: ref, reason: reason,
        details: _details.text.trim());
      if (mounted) Navigator.pop(context, ref);
    } catch (e) {
      if (mounted) setState(() { _busy = false; _problem = friendlyError(e); });
    }
  }

  @override
  Widget build(BuildContext context) {
    final one = _one;
    final theme = Theme.of(context);
    Widget title(String text) => Padding(padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
      child: Semantics(header: true, child: Text(text, style: theme.textTheme.titleLarge)));
    return SingleChildScrollView(
      padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(context).bottom + 16),
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (one == null) ...[
          title('What do you want to report?'),
          for (final p in widget.parts) ListTile(leading: const AgoraGlyph('report'),
            title: Text('${p.what[0].toUpperCase()}${p.what.substring(1)}'), onTap: () => setState(() => _one = p)),
        ] else ...[
          title('Report ${one.what}'),
          const Padding(padding: EdgeInsets.fromLTRB(16, 0, 16, 12),
            child: Text('Tap what is wrong to send the report. The person who wrote it is not told who reported it.')),
          if (_problem != null) Padding(padding: const EdgeInsets.fromLTRB(16, 0, 16, 8), child: ProblemText(_problem!)),
          Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: TextField(controller: _details,
            maxLength: 2000, minLines: 1, maxLines: 4,
            decoration: const InputDecoration(labelText: 'Anything to add? (optional)'))),
          for (final r in reportReasons) ListTile(key: Key('reason-$r'), enabled: !_busy,
            title: Text(reportReasonWords[r] ?? r), onTap: () => _send(r)),
        ],
      ]));
  }
}
