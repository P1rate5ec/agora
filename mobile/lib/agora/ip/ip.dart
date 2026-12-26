/// Seals, IP registry, Clean Title and the contribution ledger on the phone: what the rest of the app hooks into.
/// Every screen shows only when `GET /v1/features` lists its module.
library;

import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../api/json_http.dart';
import '../features/launch_features.dart';
import '../links.dart' show AppLink;
import '../widgets/agora_glyph.dart';
import 'clean_title.dart';
import 'ledger.dart';
import 'ledger_agreement.dart';
import 'record.dart';
import 'registry.dart';
import 'seal_detail.dart';
import 'seals.dart';
import 'title_page.dart';
import 'widgets.dart';

/// Server module names (they also make the Tools button show).
const ipModules = {'seal', 'ipregistry', 'cleantitle', 'ledger'};

/// The rows on the Tools screen, only for the modules that are on.
List<Widget> ipTiles(BuildContext context, LaunchFeatures on) {
  Widget tile(String module, String glyph, String title, String subtitle, Widget Function() screen) {
    final label = on.labelOf(module);
    return ListTile(key: Key('tool-$module'), leading: AgoraGlyph(glyph), title: Text(title), subtitle: Text(subtitle),
      trailing: label == null ? null : Chip(label: Text(label)), onTap: () => push<void>(context, screen()));
  }
  return [
    if (on.isOn('seal')) tile('seal', 'seal', 'Seals', 'Show later that you had a file or an idea at a certain time',
      () => const SealsScreen()),
    if (on.isOn('ipregistry')) tile('ipregistry', 'right', 'IP registry', 'What you made, who worked on it, what others may do',
      () => const RegistryScreen()),
    if (on.isOn('cleantitle')) tile('cleantitle', 'clean', 'Clean Title', 'Check what something was built from',
      () => const CleanTitleScreen()),
    if (on.isOn('ledger')) tile('ledger', 'ledger', 'Contribution ledger', 'Who did what, and what your group agreed',
      () => const LedgerScreen()),
  ];
}

/// The row on a group's page.
Widget ipGroupTile(BuildContext context, String groupId) => ListTile(key: const Key('group-ledger'),
  leading: const AgoraGlyph('ledger'), title: const Text('Contribution ledger'),
  onTap: () => push<void>(context, LedgerScreen(groupId: groupId)));

String? _id(Object? v) => v == null || '$v'.isEmpty ? null : '$v';

/// Where a notification about these modules leads (web/src/lib/api/notifications.ts); null for every other kind.
AppLink? ipLink(AgoraNotification n) {
  final Json d = n.data;
  final record = _id(d['record_id']), title = _id(d['title_id']), seal = _id(d['seal_id']);
  switch (n.kind.split('.').first) {
    case 'seal':
      return AppLink(screen: () => seal == null ? const SealsScreen() : SealScreen(sealId: seal));
    case 'ipregistry':
      return AppLink(screen: () => title != null ? TitleScreen(titleId: title)
        : record != null ? RecordScreen(recordId: record) : const RegistryScreen());
    case 'cleantitle':
      final report = _id(d['report_id']);
      return AppLink(screen: () => report == null ? const CleanTitleScreen() : ReportScreen(reportId: report));
    case 'ledger':
      final agreement = _id(d['agreement_id']);
      return AppLink(screen: () => agreement != null ? AgreementScreen(agreementId: agreement)
        : LedgerScreen(groupId: _id(d['group_id'])));
  }
  return null;
}
