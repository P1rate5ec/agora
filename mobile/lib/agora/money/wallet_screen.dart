import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../services.dart';
import '../widgets/parts.dart';
import 'group_money_screen.dart';
import 'kit.dart';
import 'money_text.dart';
import 'paged_list.dart';
import 'payments_api.dart';
import 'statement_screen.dart';

/// Wallet: what I hold, what I still owe, and my groups' wallets. To read, not to pay: adding money and paying a share
/// are done on the Agora website.
class WalletScreen extends StatelessWidget {
  const WalletScreen({super.key});

  @override
  Widget build(BuildContext context) => const FeatureGate(feature: Feature.payments, title: 'Wallet', child: _Wallet());
}

typedef _Data = ({PayConfig config, List<Wallet> wallets, List<Share> owed, Wallet? pool});

class _Wallet extends StatelessWidget {
  const _Wallet();

  Future<_Data> _load(AgoraServices s) async {
    final api = PaymentsApi(s.agora.http);
    final config = api.config(), wallets = api.myWallets(), owed = api.myShares();
    final pool = api.pool().then<Wallet?>((p) => p, onError: (Object _) => null);
    await Future.wait<Object?>([config, wallets, owed, pool]);
    return (config: await config, wallets: await wallets, owed: await owed, pool: await pool);
  }

  @override
  Widget build(BuildContext context) {
    final s = AgoraScope.of(context);
    return Scaffold(appBar: AppBar(title: const Text('Wallet')), body: PageLoader<_Data>(
      load: () => _load(s),
      builder: (context, d, reload) => [
        ModeNote(d.config),
        _Owed(d.owed),
        for (final w in d.wallets) WalletCard(name: 'My wallet', wallet: w),
        if (d.wallets.isEmpty) const EmptyNote(glyph: 'pay', title: 'No wallet yet'),
        const MoneySection(title: 'Adding money', glyph: 'deposit', children: [
          OnTheWebsite('Money is added, and shares are paid, on the Agora website. In the app you can follow '
            'everything.')]),
        const _Groups(),
        if (d.pool case final Wallet pool) MoneySection(title: 'Shared pool', glyph: 'aid', children: [
          Fact('In the pool', moneyText(pool.balance, pool.currency)),
          const Quiet('Members give to this pool so that nobody has to leave a group over a share they cannot pay. '
            'A group admin asks; Agora staff outside that group decide.'),
        ]),
      ]));
  }
}

/// Practice payments, or paused: the server's own words.
class ModeNote extends StatelessWidget {
  const ModeNote(this.config, {super.key});

  final PayConfig config;

  @override
  Widget build(BuildContext context) => !config.paused && config.modeText.isEmpty ? const SizedBox.shrink()
    : MoneySection(children: [
        if (config.paused) const Text('Payments are paused. Balances and statements stay visible.'),
        if (config.modeText.isNotEmpty) Text(config.modeText),
      ]);
}

/// One wallet: its balance and the way to its statement.
class WalletCard extends StatelessWidget {
  const WalletCard({super.key, required this.name, required this.wallet});

  final String name;
  final Wallet wallet;

  @override
  Widget build(BuildContext context) => MoneySection(title: name, glyph: 'pay', children: [
    MergeSemantics(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const Quiet('Balance'),
      Text(moneyText(wallet.balance, wallet.currency), style: Theme.of(context).textTheme.headlineSmall?.copyWith(
        color: wallet.balance < 0 ? Theme.of(context).colorScheme.error : null)),
    ])),
    if (wallet.balance < 0) const Text('This wallet is below zero. A payment was returned after its money was used.')
    else if (wallet.lowSince != null) const Text('This wallet is running low.'),
    Buttons([OutlinedButton(onPressed: () => openScreen(context, StatementScreen(name: name, wallet: wallet)),
      child: const Text('Statement'))]),
    if (wallet.notice.isNotEmpty) Quiet(wallet.notice),
  ]);
}

class _Owed extends StatelessWidget {
  const _Owed(this.owed);

  final List<Share> owed;

  @override
  Widget build(BuildContext context) => MoneySection(title: 'What you owe', glyph: 'group', accent: owed.isNotEmpty,
    children: [
      if (owed.isEmpty) const Text('Nothing. Every share is settled.')
      else ...[
        for (final x in owed) AmountLine(x.planName, moneyText(x.amount, x.currency), strong: true, detail: [
          if (x.groupName.isNotEmpty) x.groupName, monthWords(x.period),
          if (x.poolRequested) 'the shared pool was asked to cover it'].join(' · ')),
        const OnTheWebsite('You pay your share on the Agora website.'),
      ],
    ]);
}

/// My groups, each with its wallet and split plans. Its own request: the wallet stays readable when it fails.
class _Groups extends StatefulWidget {
  const _Groups();

  @override
  State<_Groups> createState() => _GroupsState();
}

class _GroupsState extends State<_Groups> {
  late var _groups = _load();

  Future<List<(String, String)>> _load() async =>
    [for (final g in await AgoraScope.of(context).agora.myGroups()) (g.id, g.name)];

  @override
  Widget build(BuildContext context) => MoneySection(title: 'Groups', glyph: 'group',
    lead: 'Each group has its own wallet and can share monthly costs.', children: [
      FutureBuilder(future: _groups, builder: (context, snap) {
        if (snap.hasError) {
          return PartProblem(text: 'Your groups could not be loaded.', error: snap.error!,
            onRetry: () => setState(() { _groups = _load(); }));
        }
        final groups = snap.data;
        if (groups == null) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Loading groups'));
        if (groups.isEmpty) return const Text('You are not in a group yet.');
        return Column(children: [for (final (id, name) in groups) ListTile(contentPadding: EdgeInsets.zero,
          title: Text(name), subtitle: const Text('Wallet and split plans'),
          trailing: const Icon(Icons.chevron_right_rounded),
          onTap: () => openScreen(context, GroupMoneyScreen(groupId: id)))]);
      }),
    ]);
}
