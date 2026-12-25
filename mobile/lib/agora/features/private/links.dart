/// Where the notifications of the private features lead (the web's `notificationLink`).
library;

import 'package:flutter/widgets.dart';

import '../anomaly/home.dart';
import '../anomaly/match.dart';
import '../ftlabs/home.dart';
import '../ftlabs/project.dart';
import '../handover/documents.dart';
import '../handover/home.dart';
import '../handover/interview.dart';
import '../handover/offers.dart';
import '../handover/projects.dart';
import '../humanhand/home.dart';
import '../humanhand/record.dart';
import '../outsideear/home.dart';

/// Null: not one of these features.
Widget Function()? privateScreen(String kind, Map<String, Object?> data) {
  String? id(String key) => data[key] == null || '${data[key]}'.isEmpty ? null : '${data[key]}';
  switch (kind.split('.').first) {
    case 'outsideear':
      return () => const OutsideEarScreen();
    case 'anomaly':
      final match = id('match_id');
      return match == null ? () => const AnomalyDrawerScreen() : () => AnomalyMatchScreen(id: match);
    case 'handover':
      final interview = id('interview_id');
      if (kind == 'handover.interview' && interview != null) return () => HandoverInterviewScreen(id: interview);
      return switch (kind) {
        'handover.ready' => () => const HandoverDocumentsScreen(),
        'handover.interest' || 'handover.agreed' => () => const HandoverProjectsScreen(),
        'handover.interview' => () => const HandoverScreen(),
        _ => () => const HandoverOffersScreen(),
      };
    case 'humanhand':
      final record = id('record_id');
      return record == null ? () => const HumanHandScreen() : () => HumanRecordScreen(id: record);
    case 'ftlabs':
      final project = id('engagement_id');
      return project == null ? () => const FtLabsScreen() : () => FtProjectScreen(id: project);
  }
  return null;
}
