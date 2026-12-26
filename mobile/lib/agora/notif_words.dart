/// Notifications in words and icons: what a kind is about, its switch in Settings, and the name of each switch (the
/// web's words, `settings.notif.*`). The table itself is the server's (notif_kinds.g.dart).
library;

import 'features/launch_features.dart';
import 'glyphs.dart';
import 'notif_kinds.g.dart';

/// The kind's own row, else its feature's, else null (a kind this version does not know).
NotifRow? notifRow(String kind) {
  if (notifKinds[kind] case final NotifRow own) return own;
  String? best;
  for (final p in notifPrefixes.keys) {
    if (kind.startsWith(p) && p.length > (best?.length ?? 0)) best = p;
  }
  return best == null ? null : notifPrefixes[best];
}

/// Its icon: what it is about, never a brand.
String notifGlyph(String kind, String source) {
  final icon = notifRow(kind)?.icon;
  return icon != null && agoraGlyphs.containsKey(icon) ? icon : source == 'chat' ? 'talk' : source == 'feed' ? 'voice' : 'bell';
}

const notifCategoryWords = {
  'requests': 'People and requests', 'messages': 'Messages', 'groups': 'Groups', 'feed': 'Feed and questions',
  'discover': 'Discover', 'deals': 'Deals and trust', 'tools': 'Research tools', 'ai': 'AI',
  'recognition': 'Recognition', 'account': 'Your account', 'staff': 'Staff',
};

/// The name of a switch. A switch is a kind, or a feature that stands for every kind of its own.
const notifSwitchWords = {
  'requests': 'Requests', 'connect_request': 'Connect requests', 'request_accepted': 'Accepted connections',
  'interview_rating_due': 'Reminders to rate an interview', 'group_interview': 'Interview invitations',
  'group_interview_decision': 'Interview decisions', 'chat.message': 'Chat messages and mentions', 'groups': 'Groups',
  'group_invite': 'Group invitations', 'group_join_request': 'Requests to join your groups',
  'group_join_approved': 'Your requests to join groups', 'governance': 'Group votes and disputes',
  'feed': 'Likes, reposts and other feed activity', 'feed.mention': 'Feed mentions', 'feed.follow': 'New followers',
  'questions': 'Answers, comments and votes on your questions', 'matching': 'Suggestions on Discover',
  'matching.collision': 'Someone working on the same question', 'matching.new_fit': 'New people who fit your work',
  'reputation': 'Reputation and awards', 'support': 'Answers from support', 'moderation': 'Moderation decisions about you',
  'staffaudit': 'Staff: work that waits', 'agents.spend_limit': 'Staff: AI spending limit',
  'payments.ledger_check_failed': 'Staff: payment books check',
  'agents': 'AI drafts, briefs and study rooms', 'byoagent': 'AI apps you connected',
  'bots': 'Bots you built or that joined your groups', 'signedskills': 'Signed Skills', 'ftlabs': 'Fine-Tuning Labs',
  'houseexam': 'House Exam', 'fieldverdict': 'Field Verdict', 'score': 'Score', 'coopmodel': 'Co-op Model',
  'nearmiss': 'Near-Miss Exchange', 'outsidetesters': 'Outside Testers', 'secondopinion': 'Second Opinion',
  'escrow': 'Deals', 'payments': 'Wallet and payments', 'lookthenpay': 'Look Then Pay', 'ideamarket': 'Idea Market',
  'vault': 'Idea Vault', 'seal': 'Seals', 'ipregistry': 'IP registry', 'cleantitle': 'Clean Title',
  'humanhand': 'Human Hand records', 'ledger': 'Contribution ledger', 'rulebooks': 'Rulebooks', 'settleit': 'Settle It',
  'blindvalidation': 'Blind Validation', 'neutralground': 'Neutral Ground', 'referee': 'Forgetful Referee',
  'ifwevanish': 'If We Vanish', 'labrefs': 'Two-Way References', 'business': 'Business introductions and seats',
  'missingpiece': 'Missing Piece', 'pilotmatch': 'Pilot Match', 'coldread': 'Cold Read', 'frontdesk': 'Front Desk',
  'paperrooms': 'Paper rooms and clubs', 'datafinder': 'Who has this data', 'folklore': 'Folklore File',
  'raceradar': 'Race Radar', 'handover': 'Unfinished work and handovers', 'anomaly': 'Matches for your anomalies',
  'grantshelf': 'Grant Shelf', 'manyhands': 'Many Hands', 'overmyshoulder': 'Live bench help',
  'tally': 'Has Anyone Tried This', 'travelinganalysis': 'Traveling Analysis', 'proam': 'Pro-Am Bridge',
  'publishing': 'Publishing', 'makingof': 'The Making Of', 'surveys': 'Surveys and polls', 'workspaces': 'Workspaces',
  'tickles': 'Tickles', 'favorloops': 'Favor Loops', 'assists': 'Assists', 'outsideear': 'Outside Ear',
  'securemsg': 'Secure messages and devices',
};

/// What a row without a title says: never a raw kind.
String notifTitle(String kind) => notifSwitchWords[notifRow(kind)?.toggle] ?? 'Something new on Agora';

/// Every switch this member can use, by category: only features that are on, staff ones only for staff.
Map<String, List<String>> notifSwitches(LaunchFeatures on) {
  final out = {for (final c in notifCategories) c: <String>{}};
  for (final r in [...notifPrefixes.values, ...notifKinds.values]) {
    final toggle = r.toggle;
    // "New people who fit my work" has its own switch, shown when the server offers it.
    if (toggle == null || toggle == 'matching.new_fit' || !on.isOn(r.module)) continue;
    if (r.category == 'staff' && !on.staff) continue;
    if (!out.values.any((s) => s.contains(toggle))) out[r.category]?.add(toggle);
  }
  return {for (final e in out.entries) if (e.value.isNotEmpty) e.key: e.value.toList()};
}

/// Outside the app these say only that something waits.
bool notifPrivate(String toggle) =>
  [...notifPrefixes.values, ...notifKinds.values].any((r) => r.toggle == toggle && r.private);
