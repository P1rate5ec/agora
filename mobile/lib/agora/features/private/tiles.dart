/// The Tools tiles of Outside Ear, the Anomaly Drawer, Handover, Human Hand Record and Fine-tuning labs. Each is shown
/// only while the server lists its module (`GET /v1/features`).
library;

import 'package:material_ui/material_ui.dart';

import '../anomaly/home.dart';
import '../ftlabs/home.dart';
import '../handover/home.dart';
import '../humanhand/home.dart';
import '../outsideear/home.dart';

List<Widget> privateTiles(Widget Function(String module, String glyph, String title, String subtitle,
    Widget Function() screen) tile, bool Function(String module) isOn) => [
  if (isOn('outsideear')) tile('outsideear', 'ear', 'Outside Ear',
    'Private advice from a senior researcher', () => const OutsideEarScreen()),
  if (isOn('anomaly')) tile('anomaly', 'unusual', 'Anomaly Drawer',
    'Keep the results you cannot explain', () => const AnomalyDrawerScreen()),
  if (isOn('handover')) tile('handover', 'tool', 'Unfinished Business',
    'Hand work on, or finish what stalled', () => const HandoverScreen()),
  if (isOn('humanhand')) tile('humanhand', 'hand', 'Human Hand Record',
    'What people did in AI-assisted work', () => const HumanHandScreen()),
  if (isOn('ftlabs')) tile('ftlabs', 'study', 'Fine-tuning labs',
    'A language model adapted to your group’s work', () => const FtLabsScreen()),
];
