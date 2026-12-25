/// The Tools tiles of these four modules.
library;

import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import 'business_home.dart';
import 'settle_list.dart';
import 'surveys_home.dart';
import 'tickles_list.dart';

List<Widget> socialTiles(LaunchFeatures on,
    Widget Function(String feature, String glyph, String title, String subtitle, Widget Function() screen) tile) => [
  if (on.isOn(Feature.tickles)) tile(Feature.tickles, 'imagine', 'Tickles',
    '"What if" questions your group decides together', () => const TicklesScreen()),
  if (on.isOn(Feature.settleit)) tile(Feature.settleit, 'judge', 'Settle It',
    'Turn a disagreement into one agreed test', () => const SettleListScreen()),
  if (on.isOn(Feature.surveys)) tile(Feature.surveys, 'vote', 'Surveys & polls',
    'Answer surveys and run group polls', () => const SurveysScreen()),
  if (on.isOn(Feature.business)) tile(Feature.business, 'market', 'Startups & business',
    'Organisations, briefs and intro requests', () => const BusinessScreen()),
];
