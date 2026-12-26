/// Where a notification about these four modules leads (the server's kinds and `data` keys).
library;

import '../api/agora_models.dart';
import '../links.dart' show AppLink;
import 'business_home.dart';
import 'business_org.dart';
import 'settle_detail.dart';
import 'settle_list.dart';
import 'survey_poll.dart';
import 'survey_take.dart';
import 'surveys_home.dart';
import 'tickle_detail.dart';
import 'tickles_list.dart';

/// Null: not one of these modules.
AppLink? socialLinkFor(AgoraNotification n) {
  String? id(String key) {
    final v = n.data[key];
    return v == null || '$v'.isEmpty ? null : '$v';
  }
  switch (n.kind.split('.').first) {
    case 'tickles':
      final t = id('tickle_id');
      return AppLink(screen: () => t == null ? const TicklesScreen() : TickleScreen(tickleId: t));
    case 'settleit':
      final d = id('dispute_id');
      return AppLink(screen: () => d == null ? const SettleListScreen() : DisputeScreen(disputeId: d));
    case 'surveys':
      final s = id('survey_id');
      return AppLink(screen: () => s == null ? const SurveysScreen()
        : n.kind == 'surveys.group_poll' ? TakeSurveyScreen(surveyId: s) : ManageSurveyScreen(surveyId: s));
    case 'business':
      // Things for me to answer are under "Intros & settings"; the rest is about an organisation.
      final org = id('org');
      final mine = const {'business.intro', 'business.seat_invite'}.contains(n.kind)
        || n.kind.startsWith('business.hand_accepted') || n.kind.startsWith('business.hand_declined');
      return AppLink(screen: () => mine || org == null ? const BusinessScreen(initialTab: BusinessScreen.meTab)
        : OrgScreen(slug: org));
  }
  return null;
}
