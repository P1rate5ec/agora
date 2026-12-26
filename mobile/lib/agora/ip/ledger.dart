import 'package:material_ui/material_ui.dart';

import '../widgets/empty_note.dart';
import '../api/json_http.dart';
import '../widgets/agora_glyph.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'api.dart';
import 'ledger_agreement.dart';
import 'ledger_credit.dart';
import 'ledger_work.dart';
import 'models.dart';
import 'widgets.dart';

/// Contribution ledger, per group: who did what (confirmed by the people who were there), the credit statement, and
/// what the group agreed on.
class LedgerScreen extends StatefulWidget {
  const LedgerScreen({super.key, this.groupId});

  /// The group to show first (from a group page or a notification).
  final String? groupId;

  @override
  State<LedgerScreen> createState() => _LedgerScreenState();
}

class _LedgerScreenState extends State<LedgerScreen> {
  String? _picked;

  @override
  Widget build(BuildContext context) => IpGate(module: 'ledger', title: 'Contribution ledger', builder: (context) {
    final api = ipApi(context);
    return Scaffold(appBar: AppBar(title: const Text('Contribution ledger')),
      body: AgoraLoader<(List<({String id, String name})>, List<Json>)>(
        load: () async => (await api.groups(), await api.signedAgreements()),
        builder: (context, data, reload) {
          final (groups, signed) = data;
          final old = signed.where((a) => boolean(a['former_member'])).toList();
          final names = {for (final g in groups) g.id: g.name};
          final group = names.containsKey(_picked) ? _picked!
            : names.containsKey(widget.groupId) ? widget.groupId! : groups.isEmpty ? '' : groups.first.id;
          final left = [if (old.isNotEmpty) ...[
            const SectionTitle('Signed in groups you left'),
            for (final a in old) AgreementRow(a, onTap: () => push<void>(context, AgreementScreen(agreementId: str(a['id'])))),
          ]];
          if (group.isEmpty) {
            return Body([padded(const Text('You are not in a group yet. The ledger belongs to a group: join one, or start '
              'one with the people you work with.')), ...left]);
          }
          return DefaultTabController(length: 3, child: Column(children: [
            PickTile(label: 'Group', value: group, options: names, onChanged: (v) => setState(() => _picked = v)),
            const TabBar(isScrollable: true, tabAlignment: TabAlignment.start,
              tabs: [Tab(text: 'Work'), Tab(text: 'Credit'), Tab(text: 'Agreements')]),
            Expanded(child: TabBarView(key: ValueKey(group), children: [
              WorkTab(groupId: group),
              CreditTab(groupId: group),
              AgreementsTab(groupId: group, more: left),
            ])),
          ]));
        }));
  });
}

class AgreementRow extends StatelessWidget {
  const AgreementRow(this.agreement, {super.key, required this.onTap});
  final Json agreement;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Card(margin: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
    child: ListTile(leading: const AgoraGlyph('promise'), title: Text(str(agreement['title'])), onTap: onTap,
      subtitle: Text(agreementState(agreement))));
}

class AgreementsTab extends StatefulWidget {
  const AgreementsTab({super.key, required this.groupId, this.more = const []});
  final String groupId;
  final List<Widget> more;

  @override
  State<AgreementsTab> createState() => _AgreementsTabState();
}

class _AgreementsTabState extends State<AgreementsTab> {
  int _version = 0;

  @override
  Widget build(BuildContext context) {
    final api = ipApi(context);
    Future<void> open(String id) async {
      await push<void>(context, AgreementScreen(agreementId: id));
      if (mounted) setState(() => _version++);
    }
    return AgoraLoader<List<Json>>(key: ValueKey(_version), load: () => api.agreements(widget.groupId),
      builder: (context, all, _) => Body([
        padded(Align(alignment: AlignmentDirectional.centerStart, child: FilledButton(key: const Key('new-agreement'),
          child: const Text('New agreement'), onPressed: () async {
            final name = await askText(context, title: 'New agreement', label: 'Name', action: 'Start writing',
              required: true, maxLength: 200);
            if (name == null || !context.mounted) return;
            Json? made;
            if (await act(context, () async => made = await api.createAgreement(widget.groupId, name)) && mounted) {
              await open(str(made!['id']));
            }
          }))),
        padded(small(context, 'You start from a short plain-language template. Nothing counts until everyone in the group '
          'has signed.')),
        if (all.isEmpty) const EmptyNote(glyph: 'ledger', title: 'No agreements yet',
          text: 'Agree early on goals, authorship, data and code. It is easier before there is a result to argue about.'),
        for (final a in [...all]..sort((a, b) => (boolean(b['my_turn']) ? 1 : 0) - (boolean(a['my_turn']) ? 1 : 0)))
          AgreementRow(a, onTap: () => open(str(a['id']))),
        ...widget.more,
      ]));
  }
}
