import 'package:material_ui/material_ui.dart';

import '../money/deals_screen.dart';
import '../money/ideamarket_screen.dart';
import '../money/lookthenpay_screen.dart';
import '../money/wallet_screen.dart';
import '../ai/approvals_screen.dart';
import '../ai/connected_ai_screen.dart';
import '../ai/my_ai_screen.dart';
import '../ai/rooms_screen.dart';
import '../ai/skills_screen.dart';
import '../ip/ip.dart' show ipTiles;
import '../screens/profile.dart';
import '../securemsg/ui/home.dart';
import '../services.dart';
import '../social/hub.dart';
import '../widgets/loader.dart';
import 'cold_read.dart';
import 'data_finder.dart';
import 'assists_client.dart' show assistKindLabel;
import 'assists_screen.dart';
import 'features_client.dart';
import 'front_desk.dart';
import 'launch_features.dart';
import 'missing_piece.dart';
import 'paper_rooms.dart';
import 'second_opinion.dart';
import 'oms_screen.dart';
import 'private/tiles.dart';
import 'vault_screen.dart';
import 'web_tools.dart';

export 'oms_screen.dart' show OverMyShoulderScreen;
import '../widgets/agora_glyph.dart';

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
        if (on.isOn(Feature.agents)) ...[
          tile(Feature.agents, 'proxy', 'My AI', 'Your own assistant: briefs, drafts and usage',
            () => const MyAiScreen()),
          tile(Feature.agents, 'write', 'AI drafts', 'Read, change and approve what an AI wrote for you',
            () => const ApprovalsScreen()),
          tile(Feature.agents, 'group', 'AI study rooms', 'Assistants working on one question',
            () => const RoomsScreen()),
        ],
        if (on.isOn(Feature.byoagent)) tile(Feature.byoagent, 'machine', 'Connected AIs',
          'Use Agora from the AI app you already have', () => const ConnectedAiScreen()),
        if (on.isOn(Feature.signedSkills)) tile(Feature.signedSkills, 'skill', 'Signed Skills',
          'Instructions for AI assistants, signed by experts', () => const SignedSkillsScreen()),
        if (on.isOn(Feature.secureMessages)) tile(Feature.secureMessages, 'key', 'Secure messages',
          'Private messages that Agora cannot read', () => const SecureMessagesScreen()),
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
        if (on.isOn(Feature.payments)) tile(Feature.payments, 'pay', 'Wallet',
          'Your balance, movements and what you owe', () => const WalletScreen()),
        if (on.isOn(Feature.escrow)) tile(Feature.escrow, 'promise', 'Deals',
          'Terms, deliveries and decisions', () => const DealsScreen()),
        if (on.isOn(Feature.lookThenPay)) tile(Feature.lookThenPay, 'verify', 'Look Then Pay',
          'Files that are checked before the seller is paid', () => const LookThenPayScreen()),
        if (on.isOn(Feature.ideaMarket)) tile(Feature.ideaMarket, 'imagine', 'Idea Market',
          'Sealed ideas looking for someone to build them', () => const IdeaMarketScreen()),
        ...ipTiles(context, on),
        ...socialTiles(on, tile),
        ...privateTiles(tile, on.isOn),
        // Tools with no screen here open their page of the website inside the app.
        if (hasUnknownTools(on) || webTools.any((t) => on.isOn(t.module))) const WebToolTiles(),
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
