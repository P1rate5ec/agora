import 'package:material_ui/material_ui.dart';

import 'ideamarket_api.dart';
import 'ideamarket_words.dart';
import 'kit.dart';
import 'money_text.dart';

const _maxPct = 25, _maxYears = 20, _maxAmount = 1000000;
const _currencies = ['USD', 'EUR', 'GBP'];

/// Terms as typed. [read] turns them into the body the server takes, or a sentence about what is wrong.
class TermsDraft {
  TermsDraft([IdeaTerms? t])
    : revenue = t == null || t.revenueShare > 0,
      pct = t == null || t.revenueShare == 0 ? '5' : '${t.revenueShare}'.replaceFirst(RegExp(r'\.0$'), ''),
      years = '${t == null || t.years == 0 ? 5 : t.years}', cap = amountInput(t?.cap, t?.currency ?? 'USD'),
      credit = t?.credit ?? true, share = t?.creditShare == null ? '' : '${t!.creditShare}',
      amount = amountInput(t?.amount, t?.currency ?? 'USD'), currency = t?.currency ?? 'USD', note = t?.note ?? '';

  bool revenue, credit;
  String pct, years, cap, share, amount, currency, note;

  Object read() {
    final p = double.tryParse(pct.trim().replaceAll(',', '.'));
    final y = int.tryParse(years.trim());
    final c = cap.trim().isEmpty ? null : parseAmount(cap, currency);
    final a = amount.trim().isEmpty ? null : parseAmount(amount, currency);
    final s = share.trim().isEmpty ? null : int.tryParse(share.trim());
    if (revenue && !(p != null && p > 0 && p <= _maxPct)) {
      return 'The share of net revenue is a number above 0 and up to $_maxPct.';
    }
    if (revenue && !(y != null && y >= 1 && y <= _maxYears)) {
      return 'The number of years is between 1 and $_maxYears.';
    }
    if (revenue && cap.trim().isNotEmpty && (c ?? 0) == 0) {
      return 'Write the cap as an amount such as 50000 or 50000.00, or leave it empty.';
    }
    if (amount.trim().isNotEmpty && a == null) {
      return 'Write the one-off payment as an amount such as 500 or 500.00, or leave it empty.';
    }
    if ((a ?? 0) > _maxAmount) return 'The one-off payment can be at most ${moneyText(_maxAmount, currency)}.';
    if (share.trim().isNotEmpty && !(s != null && s >= 1 && s <= 100)) {
      return 'The share of the credit is a whole number between 1 and 100.';
    }
    if (!revenue && s == null) return 'Say what share of the credit the originator gets.';
    return <String, Object?>{'revenue_share_pct': revenue ? p : 0, 'years': revenue ? y : 5,
      'cap_minor': revenue ? c : null, 'credit': !revenue || credit || s != null, 'credit_share_pct': s,
      'amount_minor': a == 0 ? null : a, 'currency': currency, 'note': note.trim()};
  }
}

/// The form for [TermsDraft]; it writes into [draft] and calls [changed].
class TermsFields extends StatefulWidget {
  const TermsFields(this.draft, {super.key, this.changed});

  final TermsDraft draft;
  final VoidCallback? changed;

  @override
  State<TermsFields> createState() => _TermsFieldsState();
}

class _TermsFieldsState extends State<TermsFields> {
  void _set(VoidCallback f) {
    setState(f);
    widget.changed?.call();
  }

  Widget _field(String label, String value, ValueChanged<String> on, {bool whole = false, String? help}) => Padding(
    padding: const EdgeInsets.only(top: 12), child: TextFormField(key: ValueKey(label), initialValue: value,
      keyboardType: TextInputType.numberWithOptions(decimal: !whole), onChanged: (v) => _set(() => on(v)),
      decoration: InputDecoration(labelText: label, helperText: help, helperMaxLines: 4)));

  @override
  Widget build(BuildContext context) {
    final d = widget.draft;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const Text('What the originator gets if it is built'),
      RadioGroup<bool>(groupValue: d.revenue, onChanged: (v) => _set(() => d.revenue = v ?? true), child: const Column(
        children: [
          RadioListTile<bool>(contentPadding: EdgeInsets.zero, value: true,
            title: Text('A share of the net revenue, and credit')),
          RadioListTile<bool>(contentPadding: EdgeInsets.zero, value: false,
            title: Text('An agreed share of the credit, no money from revenue')),
        ])),
      if (d.revenue) ...[
        _field('Share of net revenue, in %', d.pct, (v) => d.pct = v),
        _field('For how many years', d.years, (v) => d.years = v, whole: true),
        _field('Cap on the total, in ${d.currency} (optional)', d.cap, (v) => d.cap = v),
        CheckboxListTile(contentPadding: EdgeInsets.zero, controlAffinity: ListTileControlAffinity.leading,
          value: d.credit, onChanged: (v) => _set(() => d.credit = v ?? false),
          title: const Text('Name the originator as the source of the idea')),
      ] else _field("Originator's share of the credit, in %", d.share, (v) => d.share = v, whole: true,
        help: "When everyone's credit for the result adds up to 100."),
      _field('One-off payment from the builder (optional)', d.amount, (v) => d.amount = v,
        help: 'Paid once, on the Agora website, after both have signed. Leave it empty for none.'),
      Padding(padding: const EdgeInsets.only(top: 12), child: DropdownButtonFormField<String>(initialValue: d.currency,
        isExpanded: true, decoration: const InputDecoration(labelText: 'Currency'),
        items: [for (final c in {..._currencies, d.currency}) DropdownMenuItem(value: c, child: Text(c))],
        onChanged: (v) => _set(() => d.currency = v ?? d.currency))),
      Padding(padding: const EdgeInsets.only(top: 12), child: WordsField(label: 'Anything else you agree (optional)',
        max: 500, lines: 2, initial: d.note, onChanged: (v) => _set(() => d.note = v), help: 'Both sides read this before '
          'signing, so do not describe the sealed idea here. Equity and shares are not possible.')),
    ]);
  }
}

class TermsList extends StatelessWidget {
  const TermsList(this.terms, {super.key});

  final IdeaTerms? terms;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    for (final l in termLines(terms)) Padding(padding: const EdgeInsets.only(bottom: 4), child: Text('• $l')),
  ]);
}
