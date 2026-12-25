import 'dart:convert';

import 'package:material_ui/material_ui.dart';

import '../private/common.dart';
import 'client.dart';

/// Copies of a record, through the phone's share sheet.
class ExportSection extends StatefulWidget {
  const ExportSection({super.key, required this.r, required this.hh});

  final HumanRecord r;
  final HumanHandClient hh;

  @override
  State<ExportSection> createState() => _ExportSectionState();
}

class _ExportSectionState extends State<ExportSection> with Busy {
  ({String text, String note})? _journal;

  @override
  Widget build(BuildContext context) {
    final r = widget.r;
    final hh = widget.hh;
    final short = r.id.length > 8 ? r.id.substring(0, 8) : r.id;
    Widget button(String label, Future<void> Function() call) =>
      OutlinedButton(onPressed: busy ? null : () => run(call), child: Text(label));
    Future<void> file(Future<List<int>> bytes, String name, String type) async {
      final data = await bytes;
      if (context.mounted) await shareFile(context, data, name: name, mimeType: type);
    }
    return Section(title: 'Share a copy', children: [
      if (!r.sealed) const Para('A draft can be read and printed, but only a sealed record can be verified.'),
      Buttons([
        if (r.sealed) button('Verifiable record file',
          () => file(hh.exportRecord(r.id), 'human-hand-record-$short.json', 'application/json')),
        button('Page to read or print', () async {
          final p = await hh.page(r.id);
          if (context.mounted) await file(Future.value(utf8.encode(p.html)), p.filename, 'text/html');
        }),
        button('Journal AI-use statement', () async {
          final j = await hh.journal(r.id);
          if (mounted) setState(() => _journal = j);
        }),
        button('Evidence for a patent professional',
          () => file(hh.inventorship(r.id), 'inventorship-evidence-$short.json', 'application/json')),
      ]),
      Problem(problem),
      if (_journal case final j?) ...[
        const SizedBox(height: 8),
        Semantics(header: true, child: const Text('Draft statement')),
        SelectableText(j.text),
        Hint(j.note),
        Buttons([TextButton(onPressed: () => shareText(context, j.text, subject: r.title),
          child: const Text('Share the statement'))]),
      ],
      if (r.sealed) const Hint('Anyone you give the record file to can check it on the website’s verify page.'),
    ]);
  }
}
