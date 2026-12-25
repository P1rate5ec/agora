/// Staff cannot read secure messages, so the member picks exactly what to show them. Nothing is attached by default.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../api/agora_models.dart' show reportReasons;
import '../client.dart';
import '../errors.dart';
import '../models.dart' show StoredMessage;
import 'parts.dart';

const _maxMessages = 10, _maxChars = 1500;

/// Pops with true once the report was sent.
class ReportScreen extends StatefulWidget {
  const ReportScreen({super.key, required this.device, required this.thread, required this.userId});

  final SecureDevice device;
  final String thread, userId;

  @override
  State<ReportScreen> createState() => _ReportScreenState();
}

class _ReportScreenState extends State<ReportScreen> with SecureWork {
  final _note = TextEditingController();
  final Set<String> _picked = {};
  List<StoredMessage> _msgs = const [];
  String _reason = reportReasons.first;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void dispose() {
    _note.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final r = await widget.device.messages(widget.thread, limit: 100);
      if (mounted) setState(() => _msgs = [for (final m in r.items.reversed) if (m.fromUser == widget.userId) m]);
    } on Object catch (e) {
      if (mounted) setState(() => problem = toSecureError(e));
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = widget.device, name = d.name(widget.userId);
    return SecurePage(device: d, title: (_) => Text('Report $name'), body: (context) {
      final chosen = [for (final m in _msgs) if (_picked.contains(m.key)) m];
      final chars = _note.text.runes.length + chosen.fold(0, (n, m) => n + m.body.runes.length);
      final over = chars > _maxChars || chosen.length > _maxMessages;
      return PageColumn(children: [
        Text('Agora cannot read this conversation. Staff see only what you tick here, and they will read it. $name is not told.'),
        const SizedBox(height: 16),
        DropdownButtonFormField<String>(initialValue: _reason, isExpanded: true, decoration: const InputDecoration(labelText: 'Reason'),
          items: [for (final r in reportReasons) DropdownMenuItem(value: r, child: Text(_word(r)))], onChanged: (v) => setState(() => _reason = v ?? _reason)),
        const SizedBox(height: 12),
        TextField(key: const Key('report-note'), controller: _note, minLines: 2, maxLines: 5, onChanged: (_) => setState(() {}),
          decoration: const InputDecoration(labelText: 'What happened (optional)')),
        if (_msgs.isNotEmpty) ...[
          const SizedBox(height: 16),
          Semantics(header: true, child: Text('Messages to show staff', style: Theme.of(context).textTheme.titleSmall)),
          for (final m in _msgs) CheckboxListTile(key: ValueKey('report-${m.id}'), contentPadding: EdgeInsets.zero, value: _picked.contains(m.key),
            title: Text(m.body, maxLines: 4, overflow: TextOverflow.ellipsis), subtitle: Text(dayOf(m.received)),
            onChanged: (v) => setState(() => v == true ? _picked.add(m.key) : _picked.remove(m.key))),
        ],
        const SizedBox(height: 12),
        if (over) const ProblemText('Too much for one report: at most $_maxMessages messages and $_maxChars characters. Pick fewer.'),
        if (problem != null) ProblemText(problem!.message),
        FilledButton(key: const Key('report-send'), onPressed: busy || over ? null : () async {
          final sent = await work(() => d.report(widget.userId, _reason, _note.text.trim(), chosen));
          if (sent && context.mounted) Navigator.of(context).pop(true);
        }, child: Text(busy ? 'Sending…' : 'Send report')),
      ]);
    });
  }
}

/// `self_harm` -> "Self harm".
String _word(String r) => '${r[0].toUpperCase()}${r.substring(1).replaceAll('_', ' ')}';
