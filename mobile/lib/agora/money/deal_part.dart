import 'package:material_ui/material_ui.dart';

import '../widgets/loader.dart';
import 'deals_api.dart';
import 'kit.dart';

/// What every part of the deal page gets: the deal, its API, and one way to act. After each step, also a refused one, the
/// page asks the server for the deal again: the other side may have moved it meanwhile.
class DealPart {
  const DealPart({required this.deal, required this.api, required this.reload});

  final Deal deal;
  final DealsApi api;
  final Future<void> Function() reload;

  /// Asks, runs, says [done], and reads the deal again. True when it went through.
  Future<bool> ask(BuildContext context, {required String title, required String yes, required String done,
      String no = 'Not now', bool danger = false, bool Function()? ready, bool thenReload = true,
      required List<Widget> Function(BuildContext, StateSetter) body, required Future<void> Function() run}) async {
    final ok = await askFirst(context, title: title, yes: yes, no: no, danger: danger, ready: ready, body: body, run: run);
    if (ok && context.mounted) showAgoraSnack(context, done);
    if (thenReload || !ok) await reload();
    return ok;
  }

  /// A button for a step that needs no question first.
  Widget button(String label, Future<void> Function() run, {String? done, bool primary = false}) => Builder(
    builder: (context) => RunButton(label: label, primary: primary, run: () async {
      try {
        await run();
        if (done != null && context.mounted) showAgoraSnack(context, done);
      } finally {
        await reload();
      }
    }));
}
