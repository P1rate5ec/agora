import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import '../services.dart';
import '../widgets/loader.dart';
import 'deal_dispute.dart';
import 'deal_words.dart';
import 'deals_api.dart';
import 'kit.dart';
import 'money_text.dart';
import 'prints.dart';

/// Disputes Agora staff named this member to decide. Hidden for everyone who has none.
class MediatorCases extends StatelessWidget {
  const MediatorCases(this.cases, {super.key, required this.reload});

  final List<MediatorCase> cases;
  final Future<void> Function() reload;

  Future<void> _decide(BuildContext context, MediatorCase c) async {
    int? bps = 5000;
    var reason = '';
    final done = await askFirst(context, title: 'Decide this dispute?', yes: 'Decide for good', danger: true,
      ready: () => bps != null, body: (_, set) => [
        Text('How should the ${moneyText(c.undecided, c.currency)} be divided? Compare the delivery with the written terms, '
          'nothing else.'),
        ShareField(onChanged: (v) => set(() => bps = v)),
        if (bps case final int b) Text('${percentText(b)} back to the buyer, ${percentText(10000 - b)} to the seller.'),
        WordsField(label: 'Your reason (optional)', max: 500, onChanged: (v) => reason = v),
        const Text('This is final.', style: TextStyle(fontWeight: FontWeight.w700)),
      ], run: () => DealsApi(AgoraScope.of(context).agora.http).resolve(c.disputeId, bps!, reason.trim()));
    if (done && context.mounted) showAgoraSnack(context, 'Decided.');
    await reload();
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    for (final c in cases) MoneySection(title: 'For you to decide: ${c.title}', glyph: 'decide', accent: true,
      lead: 'Agora staff asked you to decide this dispute between two other members.', children: [
        AmountLine('To decide', moneyText(c.undecided, c.currency), strong: true),
        if (c.deliverable.isNotEmpty) Fact('Agreed', c.deliverable),
        for (final m in c.steps) Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          AmountLine(str(m['description'], 'A step'), moneyText(integer(m['amount_minor']), c.currency),
            detail: stepState(str(m['state']))),
          if (str(m['delivery_note']).isNotEmpty) QuoteText('Delivered with: ${str(m['delivery_note'])}'),
          PrintsOnRecord(strList(m['files'])),
        ]),
        for (final n in c.notes) CaseNoteView(n),
        if (c.notes.isEmpty && c.statement.isNotEmpty) QuoteText(c.statement),
        Buttons([FilledButton(onPressed: () => _decide(context, c), child: const Text('Decide'))]),
      ]),
  ]);
}
