import 'package:material_ui/material_ui.dart';

import '../glyphs.dart' show agoraRouteGlyphs;
import '../screens/support.dart' show agoraWebUrl, webPage;
import '../services.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/loader.dart' show showAgoraSnack;
import 'feature_parts.dart' show openAddress;
import 'launch_features.dart';

/// Tools that have a page on Agora's website and no screen of their own here yet. A tool the server switches on
/// (`GET /v1/features`) is never a dead entry: its page opens inside the app, in the system's own browser view.
/// The names and words are the web's (web/src/lib/features.ts, features-wave2.ts).
class WebTool {
  const WebTool(this.module, this.path, this.title, this.subtitle);

  /// Server module that switches it on.
  final String module;
  final String path;
  final String title;
  final String subtitle;
}

const webTools = [
  WebTool('missingpiece', '/opportunities', 'Opportunities', 'Grants, calls and jobs, closest to your work first'),
  WebTool('missingpiece', '/replicate', 'Replicate This', 'Ask others to repeat a finding, or repeat one'),
  WebTool('workspaces', '/workspaces', 'Workspaces', 'A private server for your group: files, notebooks, code'),
  WebTool('publishing', '/publishing', 'Publishing', 'Write papers with your group and review in the open'),
  WebTool('makingof', '/making-of', 'The Making Of', 'The story behind a paper, with everyone’s yes'),
  WebTool('rosetta', '/rosetta', 'Blind Spot Report', 'Work from neighbouring fields you may be missing'),
  WebTool('tally', '/has-anyone-tried', 'Has Anyone Tried This', 'Ask groups quietly. You get totals, never names'),
  WebTool('favorloops', '/favor-loops', 'Favor Loops', 'Offer and ask for small favours'),
  WebTool('grantshelf', '/grant-shelf', 'Grant Shelf', 'Borrow past grant applications, or lend yours'),
  WebTool('manyhands', '/many-hands', 'Many Hands', 'One protocol, many labs, shared authorship rules'),
  WebTool('proam', '/pro-am', 'Pro-Am Bridge', 'Skilled amateurs take on data requests'),
  WebTool('labrefs', '/references', 'Two-Way References', 'Privately ask people who worked in a lab'),
  WebTool('folklore', '/folklore', 'Folklore File', 'The unwritten rules of a lab, field or instrument'),
  WebTool('raceradar', '/race-radar', 'Race Radar', 'Find out privately if someone works on the same thing'),
  WebTool('blindvalidation', '/blind-validation', 'Blind Validation', 'An independent lab checks a result unseen'),
  WebTool('neutralground', '/neutral-ground', 'Neutral Ground', 'A sealed room where two groups compare data'),
  WebTool('referee', '/forgetful-referee', 'Forgetful Referee', 'Find out whether two secrets overlap'),
  WebTool('travelinganalysis', '/traveling-analysis', 'Traveling Analysis', 'Send your code to the data instead'),
  WebTool('rulebooks', '/rulebooks', 'Rulebooks', 'Your group votes on default ownership shares'),
  WebTool('ifwevanish', '/if-we-vanish', 'If We Vanish', 'Released to people you name if your group goes quiet'),
  WebTool('houseexam', '/house-exam', 'House Exam', 'A group’s private exam for AI models'),
  WebTool('score', '/score', 'Score', 'Test one group’s model on another group’s data'),
  WebTool('fieldverdict', '/field-verdict', 'Field Verdict', 'Experts vote blind on which AI model answers best'),
  WebTool('coopmodel', '/co-op-model', 'Co-op Model', 'Groups train one model together, under agreed rules'),
  WebTool('nearmiss', '/near-miss', 'Near-Miss Exchange', 'Share AI near-misses within trusted circles'),
  WebTool('outsidetesters', '/outside-testers', 'Outside Testers', 'Outsiders test a group’s model under agreed rules'),
  WebTool('passport', '/agent-passport', 'Agent Passport', 'Show who answers for your AI agent'),
  WebTool('pilotmatch', '/pilot-match', 'Pilot Match', 'Makers of research tools meet labs that want to try them'),
];

/// Modules that are not tools of their own: nothing to list for them.
const _behindTheScenes = {'avatars', 'questions', 'reputation', 'waitlist'};

/// A tool that is on, that this version of the app has never heard of.
bool hasUnknownTools(LaunchFeatures on) {
  final known = {...coreFeatures, ..._behindTheScenes, ...Feature.tools, Feature.bots,
    for (final t in webTools) t.module};
  return on.enabled.any((m) => !known.contains(m));
}

/// The page of [path] on Agora's website, inside the app. Says so plainly when this build does not know the address.
Future<void> openWebPage(BuildContext context, String path, {String base = agoraWebUrl}) async {
  final url = webPage(path, base: base);
  if (url != null) return openAddress(context, '$url');
  showAgoraSnack(context, 'This is on Agora’s website. Open it in your browser.');
}

/// The website part of the Tools screen; nothing when no such tool is on.
class WebToolTiles extends StatelessWidget {
  const WebToolTiles({super.key, this.base = agoraWebUrl});

  final String base;

  @override
  Widget build(BuildContext context) {
    final on = AgoraScope.of(context).launchFeatures;
    Widget tile(String path, String title, String subtitle, String? label) => ListTile(key: Key('web-tool-$path'),
      leading: AgoraGlyph(agoraRouteGlyphs[path] ?? 'tool'), title: Text(title), subtitle: Text(subtitle),
      trailing: label == null ? const Icon(Icons.open_in_new_rounded, size: 18, semanticLabel: 'Opens a web page')
        : Chip(label: Text(label)),
      onTap: () => openWebPage(context, path, base: base));
    return Column(children: [
      for (final t in webTools) if (on.isOn(t.module)) tile(t.path, t.title, t.subtitle, on.labelOf(t.module)),
      if (hasUnknownTools(on)) tile('/tools', 'More tools', 'Newer than this version of the app', null),
    ]);
  }
}

/// Module -> the id in a notification's data that names its page (web/src/lib/api/notifications.ts).
const _items = {'referee': 'session_id', 'score': 'proposal_id', 'travelinganalysis': 'package_id',
  'houseexam': 'exam_id', 'blindvalidation': 'study_id', 'outsidetesters': 'programme_id', 'makingof': 'story_id',
  'pilotmatch': 'pilot_id'};

/// Where a notification about one of [webTools] leads on the website; null for every other kind. A path the server
/// sent wins, when it is a page of this site.
({String module, String path})? webToolPage(String kind, Map<String, Object?> data) {
  final module = kind.split('.').first;
  final tool = webTools.where((t) => t.module == module && t.module != 'missingpiece').firstOrNull;
  if (tool == null) return null;
  final link = '${data['link'] ?? ''}';
  if (RegExp(r'^/[A-Za-z0-9]').hasMatch(link) && !link.contains('\\')) return (module: module, path: link);
  String? id(String key) => '${data[key] ?? ''}'.isEmpty ? null : Uri.encodeComponent('${data[key]}');
  final item = _items[module] == null ? null : id(_items[module]!);
  final path = switch (module) {
    'publishing' => switch ((id('invitation_id'), id('journal_id'), id('manuscript_id'))) {
      (final String review, _, _) => '/publishing/reviews/$review',
      (_, final String journal, _) => '/publishing/journals/$journal',
      (_, _, final String text) when kind != 'publishing.draft_deleted' && kind != 'publishing.author_removed'
        => '/publishing/$text',
      _ => tool.path},
    'pilotmatch' when item == null && id('invite_id') != null => '/pilot-match/invites/${id('invite_id')}',
    'folklore' => '/folklore?tab=${kind == 'folklore.status' ? 'mine' : 'review'}',
    _ => item == null ? tool.path : '${tool.path}/$item',
  };
  return (module: module, path: path);
}
