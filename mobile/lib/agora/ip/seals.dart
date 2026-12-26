import 'package:material_ui/material_ui.dart';

import '../widgets/empty_note.dart';
import '../api/json_http.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/loader.dart';
import 'api.dart';
import 'check_proof.dart';
import 'models.dart';
import 'seal_detail.dart';
import 'seal_new.dart';
import 'widgets.dart';

/// Seals: mine, the ones waiting for me, and checking a file against a proof.
class SealsScreen extends StatefulWidget {
  const SealsScreen({super.key});

  @override
  State<SealsScreen> createState() => _SealsScreenState();
}

class _SealsScreenState extends State<SealsScreen> {
  int _version = 0;

  @override
  Widget build(BuildContext context) => IpGate(module: 'seal', title: 'Seals', builder: (context) {
    final api = ipApi(context);
    Future<void> open(Widget screen) async {
      await push<void>(context, screen);
      if (mounted) setState(() => _version++);
    }
    Widget list(Future<List<Json>> Function() load, String empty, String why) => AgoraLoader<List<Json>>(
      key: ValueKey('$_version $empty'), load: load, builder: (context, seals, reload) => seals.isEmpty
        ? emptyPage(glyph: 'seal', title: empty, text: why)
        : Body([for (final x in [...seals]..sort((a, b) => (boolean(b['can_approve']) ? 1 : 0) - (boolean(a['can_approve']) ? 1 : 0)))
            _SealRow(x, onTap: () => open(SealScreen(sealId: str(x['seal_id']))))]));
    return DefaultTabController(length: 3, child: Scaffold(
      appBar: AppBar(title: const Text('Seals'), bottom: const TabBar(isScrollable: true, tabAlignment: TabAlignment.start,
        tabs: [Tab(text: 'My seals'), Tab(text: 'For me'), Tab(text: 'Check a file')])),
      floatingActionButton: FloatingActionButton.extended(key: const Key('seal-new'), icon: const Icon(Icons.add_rounded),
        label: const Text('Seal'), tooltip: 'Seal a file or a text', onPressed: () => open(const NewSealScreen())),
      body: TabBarView(children: [
        list(api.mySeals, 'No seals yet', 'Seal a file to show later that you had exactly this version at this time.'),
        list(api.sharedSeals, 'Nothing waits for you', 'When someone names you to approve opening a seal, or a seal '
          'opens for you, it shows here.'),
        const CheckProofView(),
      ])));
  });
}

/// The state of a seal in words.
Widget sealState(Json x) => boolean(x['can_approve'])
  ? const StateLine('Needs your answer', tone: Tone.warn, glyph: 'consent')
  : boolean(x['released']) ? const StateLine('Open', tone: Tone.ok, glyph: 'open')
  : x['release_policy'] != null ? const StateLine('Closed until the rule is met', tone: Tone.quiet, glyph: 'wait')
  : const StateLine('Sealed', tone: Tone.ok, glyph: 'seal');

class _SealRow extends StatelessWidget {
  const _SealRow(this.x, {required this.onTap});
  final Json x;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final title = str(x['title']);
    return Card(margin: const EdgeInsets.symmetric(horizontal: 12, vertical: 6), child: ListTile(
      leading: AgoraGlyph(boolean(x['has_ciphertext']) ? 'storehouse' : 'seal'),
      title: Text(title.isEmpty ? 'Untitled seal' : title), onTap: onTap,
      subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('${boolean(x['is_owner']) ? 'Sealed' : 'Sealed by ${str(x['owner_name'])},'} ${day(obj(x['timestamp'])['at'])}'
          '${boolean(x['has_ciphertext']) ? ' · content kept with Agora' : ''}'),
        sealState(x),
        if (x['release_policy'] != null && !boolean(x['released'])) Text(ruleText(x)),
      ])));
  }
}
