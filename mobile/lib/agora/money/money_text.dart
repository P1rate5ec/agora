/// Exact amounts, percentages and dates of the money screens. Amounts are whole minor units (cents, satoshis) and are
/// never turned into floating point. The same sums as the server (escrow/money.py) and the web (lib/money.ts).
library;

const _exponents = {'JPY': 0, 'SATS': 0, 'BTC': 8};

int exponentOf(String currency) => _exponents[currency.toUpperCase()] ?? 2;

/// "1,250.00", "−3.00" (a real minus sign).
String plainAmount(int minor, String currency) {
  final exp = exponentOf(currency);
  final digits = minor.abs().toString().padLeft(exp + 1, '0');
  final whole = digits.substring(0, digits.length - exp)
    .replaceAllMapped(RegExp(r'\B(?=(\d{3})+(?!\d))'), (_) => ',');
  return '${minor < 0 ? '\u2212' : ''}$whole${exp == 0 ? '' : '.${digits.substring(digits.length - exp)}'}';
}

/// "12.50 CAD": the code, not a symbol, because "$" alone does not say which dollar.
String moneyText(int minor, String currency) => '${plainAmount(minor, currency)}\u00a0$currency';

/// "+12.50 CAD" or "−3.00 CAD", for statement lines.
String signedMoney(int minor, String currency) => '${minor > 0 ? '+' : ''}${moneyText(minor, currency)}';

/// What someone typed ("25", "25.5", "1,250.00", "25,50") as minor units; null when it is not an exact amount.
int? parseAmount(String text, String currency) {
  final exp = exponentOf(currency);
  var t = text.trim().replaceAll(RegExp(r'\s'), '');
  if (exp == 2 && RegExp(r'^\d+,\d{1,2}$').hasMatch(t)) {
    t = t.replaceFirst(',', '.');
  } else if (RegExp(r'^\d{1,3}(,\d{3})+(\.\d+)?$').hasMatch(t)) {
    t = t.replaceAll(',', '');
  }
  final m = RegExp(r'^(\d{1,12})(?:\.(\d*))?$').firstMatch(t);
  final part = m?.group(2) ?? '';
  if (m == null || part.length > exp) return null;
  return int.parse('${m.group(1)}${part.padRight(exp, '0')}');
}

/// Minor units for a text field: 120050 -> "1200.50"; empty for nothing.
String amountInput(int? minor, String currency) =>
  minor == null || minor == 0 ? '' : plainAmount(minor, currency).replaceAll(',', '');

/// Agora's fee on an amount, half up, like the server.
int feeOf(int minor, int bps) => (minor * bps + 5000) ~/ 10000;

/// Basis points as people read them: 250 -> "2.5%".
String percentText(int bps) {
  final s = (bps / 100).toStringAsFixed(2).replaceFirst(RegExp(r'\.?0+$'), '');
  return '$s%';
}

/// A typed percentage with at most two decimals as basis points, or null.
int? bpsOf(String text) {
  final m = RegExp(r'^(\d{1,3})(?:[.,](\d{1,2}))?$').firstMatch(text.trim());
  if (m == null) return null;
  final bps = int.parse(m.group(1)!) * 100 + int.parse((m.group(2) ?? '').padRight(2, '0'));
  return bps <= 10000 ? bps : null;
}

const _months = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
  'November', 'December'];

String _two(int n) => n.toString().padLeft(2, '0');

/// "24 Dec 2026", in the phone's own time zone.
String dateWords(DateTime? d) {
  if (d == null) return '';
  final l = d.toLocal();
  return '${l.day} ${_months[l.month - 1].substring(0, 3)} ${l.year}';
}

/// "24 Dec 2026, 14:05", in the phone's own time zone.
String timeWords(DateTime? d) {
  if (d == null) return '';
  final l = d.toLocal();
  return '${dateWords(l)}, ${_two(l.hour)}:${_two(l.minute)}';
}

/// A calendar day from the server ("2026-12-01") as that day everywhere, not midnight UTC (the day before in the Americas).
String calendarDay(String? iso) {
  final m = RegExp(r'^(\d{4})-(\d{2})-(\d{2})').firstMatch(iso ?? '');
  if (m == null) return '';
  return dateWords(DateTime(int.parse(m.group(1)!), int.parse(m.group(2)!), int.parse(m.group(3)!)));
}

/// "2026-12-01" for a query, from a picked day.
String dayParam(DateTime d) => '${d.year.toString().padLeft(4, '0')}-${_two(d.month)}-${_two(d.day)}';

/// "2026-12" as "December 2026".
String monthWords(String period) {
  final m = RegExp(r'^(\d{4})-(\d{2})$').firstMatch(period);
  final month = int.tryParse(m?.group(2) ?? '') ?? 0;
  return month < 1 || month > 12 ? period : '${_months[month - 1]} ${m!.group(1)}';
}

/// "4.6 KB".
String fileSizeText(int bytes) {
  if (bytes < 1024) return '$bytes B';
  final units = ['KB', 'MB', 'GB'];
  var v = bytes / 1024, i = 0;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i++;
  }
  return '${v.toStringAsFixed(v < 10 ? 1 : 0)} ${units[i]}';
}

/// The first letter in upper case.
String capital(String s) => s.isEmpty ? s : '${s[0].toUpperCase()}${s.substring(1)}';
