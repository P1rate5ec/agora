import 'package:material_ui/material_ui.dart';

import '../screens/requests.dart' show openJitsi;
import '../screens/profile.dart';
import '../services.dart';
import '../widgets/loader.dart';
import 'assists_client.dart' show assistKindLabel;
import 'assists_screen.dart';
import 'cold_read.dart';
import 'data_finder.dart';
import 'features_client.dart';
import 'front_desk.dart';
import 'launch_features.dart';
import 'missing_piece.dart';
import 'paper_rooms.dart';
import 'second_opinion.dart';
import 'vault_screen.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/errors.dart';
import '../widgets/parts.dart';

/// Entry list for the phone-first tools. Only tools whose module GET /v1/features lists are shown (third-pass N3:
/// non-core features are switched off on the server at launch), each with its release-state label
/// (launch_features.dart: one client for on/off and channels).
class FeaturesHub extends StatelessWidget {
  const FeaturesHub({super.key});

  void _go(BuildContext context, Widget w) =>
    Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => w));

  @override
  Widget build(BuildContext context) {
    final on = AgoraScope.of(context).launchFeatures;
    return ListenableBuilder(listenable: on, builder: (context, _) {
      Widget tile(String feature, String glyph, String title, String subtitle, Widget Function() screen) {
        final label = on.labelOf(feature);
        return ListTile(leading: AgoraGlyph(glyph), title: Text(title), subtitle: Text(subtitle),
          trailing: label == null ? null : Chip(label: Text(label)),
          onTap: () => _go(context, screen()));
      }
      final tiles = <Widget>[
        if (on.isOn(Feature.overMyShoulder)) tile(Feature.overMyShoulder, 'shoulder', 'Over My Shoulder',
          'Live help on an instrument or setup, by video', () => const OverMyShoulderScreen()),
        if (on.isOn(Feature.secondOpinion)) tile(Feature.secondOpinion, 'diagnose', 'Second Opinion',
          'Ask a teammate or an expert to check something', () => const SecondOpinionScreen()),
        if (on.isOn(Feature.missingPiece)) tile(Feature.missingPiece, 'lack', 'Missing Piece',
          'Find the skill your project lacks, or be the one who has it', () => const MissingPieceScreen()),
        if (on.isOn(Feature.coldRead)) tile(Feature.coldRead, 'read', 'Cold Read',
          'Read an abstract for 60 seconds, then say what you understood', () => const ColdReadScreen()),
        if (on.isOn(Feature.frontDesk)) tile(Feature.frontDesk, 'receive', 'Front Desk',
          'Answer questions about your papers', () => const FrontDeskScreen()),
        if (on.isOn(Feature.paperRooms)) tile(Feature.paperRooms, 'discourse', 'Paper Rooms',
          'Talk about one paper, and the journal clubs of your groups', () => const PaperRoomsScreen()),
        if (on.isOn(Feature.dataFinder)) tile(Feature.dataFinder, 'resources', 'Who Has This Data',
          'Find a group that holds the data you need', () => const DataFinderScreen()),
        if (on.isOn(Feature.assists)) tile(Feature.assists, 'aid', 'Assists',
          'Thank someone who got you unstuck', () => const AssistsScreen()),
        if (on.isOn(Feature.vault)) tile(Feature.vault, 'storehouse', 'Idea Vault',
          'Encrypted notes with a timestamp', () => const VaultScreen()),
        if (on.anyOn(const [Feature.workspaces, Feature.payments, Feature.escrow]))
          const ListTile(leading: AgoraGlyph('place'), title: Text('Workspaces and payments'),
            subtitle: Text('View-only on the phone; purchases and deals are made on the web.')),
      ];
      return Scaffold(
        appBar: AppBar(title: const Text('Tools')),
        body: tiles.isEmpty
          ? const Center(child: Padding(padding: EdgeInsets.all(24),
              child: Text('More tools open in waves, after they are tested.')))
          // Collision of the Week (matching, core) sits on top whenever there is a tool to show.
          : ListView(children: [const CollisionCard(), ...tiles]));
    });
  }
}

/// Collision of the Week: one surprising cross-field match.
class CollisionCard extends StatelessWidget {
  const CollisionCard({super.key});

  @override
  Widget build(BuildContext context) {
    final c = AgoraScope.of(context).features;
    return ConstrainedBox(constraints: const BoxConstraints(minHeight: 170), child: AgoraLoader<Collision>(
      load: c.collision,
      builder: (context, col, reload) => Card(margin: const EdgeInsets.all(12), child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('Collision of the Week', style: Theme.of(context).textTheme.titleMedium),
          if (!col.optedIn) ...[
            const Text('One surprising person from another field, once a week.'),
            TextButton(onPressed: () async {
              await c.setCollisionOptIn(true);
              await reload();
            }, child: const Text('Turn on')),
          ] else if (col.userId == null)
            const Text('No collision this week yet.')
          else ...[
            Text(col.displayName ?? col.userId!, style: Theme.of(context).textTheme.titleSmall),
            if (col.bridge != null) Text(col.bridge!, maxLines: 2, overflow: TextOverflow.ellipsis),
            TextButton(onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(
              builder: (_) => ProfileScreen(userId: col.userId))), child: const Text('View profile')),
          ],
        ])))));
  }
}

class OverMyShoulderScreen extends StatefulWidget {
  const OverMyShoulderScreen({super.key});

  @override
  State<OverMyShoulderScreen> createState() => _OverMyShoulderScreenState();
}

class _OverMyShoulderScreenState extends State<OverMyShoulderScreen> {
  final _instrument = TextEditingController();
  final _problem = TextEditingController();
  bool _onCall = false;
  int _reload = 0;

  @override
  void dispose() {
    _instrument.dispose();
    _problem.dispose();
    super.dispose();
  }

  Future<void> _join(Future<VideoSession> Function() get) async {
    try {
      final s = await get();
      // The room opens with the rear camera hint (jitsi.py camera_hint=rear);
      // switching cameras is in Jitsi's own UI.
      if (mounted) await openJitsi(context, s.url);
    } catch (e) {
      if (mounted) showAgoraError(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = AgoraScope.of(context).features;
    return Scaffold(
      appBar: AppBar(title: const Text('Over My Shoulder')),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        SwitchListTile(key: const Key('oms-on-call'), value: _onCall,
          title: const Text('On call now (2 hours)'),
          subtitle: const Text('Get pinged when someone needs help with your instruments'),
          onChanged: (v) async {
            try {
              await c.setOnCall(v ? 120 : 0);
              setState(() => _onCall = v);
            } catch (e) {
              if (context.mounted) showAgoraError(context, e);
            }
          }),
        const Divider(),
        Text('Ask for help', style: Theme.of(context).textTheme.titleMedium),
        TextField(controller: _instrument, decoration: const InputDecoration(labelText: 'Instrument or setup')),
        TextField(controller: _problem, maxLength: 300, decoration: const InputDecoration(labelText: 'What is wrong?')),
        FilledButton(onPressed: () async {
          if (_instrument.text.trim().isEmpty || _problem.text.trim().isEmpty) return;
          try {
            final r = await c.requestHelp(instrument: _instrument.text.trim(), problem: _problem.text.trim());
            _problem.clear();
            if (context.mounted) {
              showAgoraSnack(context, 'Looking for a helper. ${r.notices.isEmpty ? '' : r.notices.first}');
            }
            setState(() => _reload++);
          } catch (e) {
            if (context.mounted) showAgoraError(context, e);
          }
        }, child: const Text('Request help')),
        const SizedBox(height: 16),
        SizedBox(height: 400, child: AgoraLoader<(List<HelpRequest>, List<HelpRequest>)>(
          key: ValueKey(_reload),
          load: () async => (await c.myHelpRequests(), await c.helpPings()),
          builder: (context, data, reload) {
            final (mine, pings) = data;
            return ListView(children: [
              for (final r in pings) ActionRow(
                leading: const AgoraGlyph('aid'),
                title: Text('${r.instrument}: ${r.problem}'),
                subtitle: Text('Asked for help · ${r.pingStatus ?? r.state}'),
                actions: r.pingStatus == 'accepted' || r.youAreHelper
                  ? [TextButton(child: const Text('Join video'), onPressed: () => _join(() => c.helpSession(r.id)))]
                  : [
                      IconButton(tooltip: 'Decline', icon: const Icon(Icons.close),
                        onPressed: () async { await c.declineHelp(r.id); await reload(); }),
                      IconButton(tooltip: 'Help now', icon: const Icon(Icons.videocam),
                        onPressed: () => _join(() => c.acceptHelp(r.id))),
                    ]),
              for (final r in mine) ActionRow(
                title: Text('${r.instrument}: ${r.problem}'),
                subtitle: Text('Your request · ${r.state}'),
                actions: [if (r.state == 'matched') TextButton(child: const Text('Join video'),
                  onPressed: () => _join(() => c.helpSession(r.id)))]),
            ]);
          })),
      ]));
  }
}

/// Assists received, shown on profiles (`GET /assists/user/{id}`).
class AssistsBadge extends StatelessWidget {
  const AssistsBadge({super.key, required this.userId});

  final String userId;

  @override
  Widget build(BuildContext context) => FutureBuilder<AssistSummary>(
    future: AgoraScope.of(context).features.assistsFor(userId),
    builder: (context, snap) {
      final s = snap.data;
      if (s == null || s.count == 0) return const SizedBox.shrink();
      return ListTile(
        leading: const AgoraGlyph('aid'),
        title: Text('${s.count} recognised assist${s.count == 1 ? '' : 's'}'),
        subtitle: s.byKind.isEmpty ? null
          : Text([for (final e in s.byKind.entries) '${assistKindLabel(e.key)} ${e.value}'].join(' · ')),
        onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(
          builder: (_) => ShownAssistsScreen(userId: userId))));
    });
}
