/// The member's switch for error reports from this phone (crash_report.dart).
library;

import 'package:material_ui/material_ui.dart';

import '../crash_report.dart';

class ErrorReportsTile extends StatefulWidget {
  const ErrorReportsTile({super.key, required this.reporter});

  final CrashReporter reporter;

  @override
  State<ErrorReportsTile> createState() => _ErrorReportsTileState();
}

class _ErrorReportsTileState extends State<ErrorReportsTile> {
  bool? _on;

  @override
  void initState() {
    super.initState();
    widget.reporter.enabled.then((v) { if (mounted) setState(() => _on = v); });
  }

  @override
  Widget build(BuildContext context) => SwitchListTile(
    key: const Key('privacy-error-reports'),
    value: _on ?? true,
    title: const Text('Send error reports'),
    subtitle: const Text('When the app breaks, Agora counts the kind of error and where in the code. '
      'Nothing you wrote or saw, and nothing that says who you are.'),
    onChanged: _on == null ? null : (v) async {
      setState(() => _on = v);
      await widget.reporter.setEnabled(v);
    });
}
