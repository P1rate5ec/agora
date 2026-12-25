import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../services.dart';
import '../widgets/loader.dart';
import 'kit.dart';
import 'money_text.dart';
import 'paged_list.dart';
import 'payments_api.dart';
import 'wallet_screen.dart';

const _modes = {'equal': 'shared equally', 'single': 'one person pays', 'custom': 'shared by agreed parts'};
const _planStates = {'active': 'Running', 'paused': 'Paused', 'cancelled': 'Cancelled'};
const _shareStates = {'open': 'To pay', 'paid': 'Paid', 'waived': 'Waived', 'cancelled': 'Not asked for any more'};

/// A group's wallets, who has paid this month, and its split plans.
class GroupMoneyScreen extends StatelessWidget {
  const GroupMoneyScreen({super.key, required this.groupId});

  final String groupId;

  @override
  Widget build(BuildContext context) => FeatureGate(feature: Feature.payments, title: 'Group money',
    child: _GroupMoney(groupId));
}

typedef _Data = ({GroupWallets group, List<Share> shares, List<SplitPlan> plans, Map<String, String> names, String me});

class _GroupMoney extends StatelessWidget {
  const _GroupMoney(this.groupId);

  final String groupId;

  Future<_Data> _load(AgoraServices s) async {
    final api = PaymentsApi(s.agora.http);
    final group = await api.groupWallets(groupId); // not a member: stops here, with the server's words
    final shares = api.groupShares(groupId), plans = api.plans(groupId);
    final members = s.agora.groupMembers(groupId), me = s.agora.me();
    await Future.wait<Object?>([shares, plans, members, me]);
    return (group: group, shares: await shares, plans: await plans,
      names: {for (final m in await members) m.userId: m.displayName}, me: (await me).userId);
  }

  @override
  Widget build(BuildContext context) {
    final s = AgoraScope.of(context);
    return Scaffold(appBar: AppBar(title: const Text('Group money')), body: PageLoader<_Data>(
      load: () => _load(s),
      builder: (context, d, reload) {
        final g = d.group;
        String name(String? id) => id == d.me ? 'You' : d.names[id] ?? 'Former member';
        return [
          if (g.archived) const MoneySection(children: [
            Text('This group is archived. No money can be added and no shares are asked for.')]),
          for (final w in g.wallets) WalletCard(name: g.groupName, wallet: w),
          _Shares(d.shares, name: name, me: d.me, admin: g.canManage, archived: g.archived, reload: reload),
          _Plans(d.plans, name: name, admin: g.canManage, archived: g.archived, needsVote: g.needsVote, reload: reload),
          MoneySection(children: [OnTheWebsite(g.canManage
            ? 'Paying a share, adding money, and starting or changing a split plan are done on the Agora website.'
            : 'Paying a share and adding money are done on the Agora website.')]),
        ];
      }));
  }
}

class _Shares extends StatelessWidget {
  const _Shares(this.shares, {required this.name, required this.me, required this.admin, required this.archived,
    required this.reload});

  final List<Share> shares;
  final String Function(String? id) name;
  final String me;
  final bool admin, archived;
  final Future<void> Function() reload;

  Future<void> _waive(BuildContext context, Share x) async {
    final done = await askFirst(context, title: 'Waive this share?', yes: 'Waive it', body: (_, _) => [
      Text('${x.userId == me ? 'You are' : '${name(x.userId)} is'} no longer asked for ${moneyText(x.amount, x.currency)}. '
        "Nobody else pays more, so the group's wallet gets less.")],
      run: () => PaymentsApi(AgoraScope.of(context).agora.http).waive(x.id));
    if (done && context.mounted) showAgoraSnack(context, 'Waived.');
    await reload();
  }

  Future<void> _pool(BuildContext context, Share x) async {
    final done = await askFirst(context, title: 'Ask the shared pool?', yes: 'Ask', body: (_, _) => [
      Text('Agora staff decide whether the shared pool of donations covers these ${moneyText(x.amount, x.currency)}.')],
      run: () => PaymentsApi(AgoraScope.of(context).agora.http).askPool(x.id));
    if (done && context.mounted) showAgoraSnack(context, 'Asked. You will be told what staff decide.');
    await reload();
  }

  @override
  Widget build(BuildContext context) {
    final months = {for (final x in shares) x.period};
    return MoneySection(title: 'Who has paid', glyph: 'tasks', children: [
      if (shares.isEmpty) const Text('Nobody owes anything. The shares of a split plan show here each month.'),
      for (final m in months) Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Semantics(header: true, child: Text(monthWords(m), style: Theme.of(context).textTheme.titleSmall)),
        Quiet(_settled([for (final x in shares) if (x.period == m && x.status != 'cancelled') x])),
        for (final x in shares) if (x.period == m) ...[
          AmountLine('${name(x.userId)}: ${(_shareStates[x.status] ?? x.status).toLowerCase()}',
            moneyText(x.amount, x.currency), detail: [x.planName,
              if (x.status == 'paid' && x.paidBy != x.userId) 'covered by ${x.paidBy == me ? 'you' : x.paidBy == null
                ? 'someone else' : name(x.paidBy)}',
              if (x.poolRequested) 'Agora staff are deciding whether the shared pool covers it'].join(' · ')),
          if (admin && x.status == 'open') Buttons([
            TextButton(onPressed: () => _waive(context, x),
              child: Text('Waive', semanticsLabel: 'Waive the share of ${name(x.userId)}')),
            if (!archived && !x.poolRequested) TextButton(onPressed: () => _pool(context, x),
              child: Text('Ask the shared pool', semanticsLabel: 'Ask the shared pool for ${name(x.userId)}')),
          ]),
        ],
      ]),
    ]);
  }

  static String _settled(List<Share> asked) =>
    '${asked.where((x) => x.status != 'open').length} of ${asked.length} settled';
}

class _Plans extends StatelessWidget {
  const _Plans(this.plans, {required this.name, required this.admin, required this.archived, required this.needsVote,
    required this.reload});

  final List<SplitPlan> plans;
  final String Function(String? id) name;
  final bool admin, archived, needsVote;
  final Future<void> Function() reload;

  Future<void> _ask(BuildContext context, {required String title, required String yes, required String text,
      bool danger = false, required String done, required Future<bool> Function(PaymentsApi api) run}) async {
    var vote = false;
    final ok = await askFirst(context, title: title, yes: yes, danger: danger,
      body: (_, _) => [Text(text), if (needsVote) const Text('The group votes on it first.')],
      run: () async => vote = await run(PaymentsApi(AgoraScope.of(context).agora.http)));
    if (ok && context.mounted) {
      showAgoraSnack(context, vote ? 'Put to a vote. Nothing changes until the group agrees.' : done);
    }
    await reload();
  }

  @override
  Widget build(BuildContext context) => MoneySection(title: 'Split plans', glyph: 'group', children: [
    if (plans.isEmpty) const Text('No split plan yet. A group admin can share a monthly cost between members.'),
    for (final p in plans) Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Semantics(header: true, child: Text(p.name, style: Theme.of(context).textTheme.titleSmall)),
      Padding(padding: const EdgeInsets.symmetric(vertical: 4), child: Wrap(spacing: 8, runSpacing: 4,
        crossAxisAlignment: WrapCrossAlignment.center, children: [
          StateTag(_planStates[p.status] ?? p.status),
          Text('${moneyText(p.monthly, p.currency)} a month, ${_modes[p.mode] ?? 'shared'}')])),
      if (p.status != 'cancelled') ...[
        if (p.uncovered > 0) Text('${moneyText(p.uncovered, p.currency)} a month is not covered, because someone with a '
          'part left the group. Nobody else pays more because of it.'),
        for (final a in p.amounts.entries) AmountLine(name(a.key), moneyText(a.value, p.currency)),
        Quiet(p.nextCharge == null ? 'Paused: no new shares are asked for.'
          : 'Shares are next asked for on ${calendarDay(p.nextCharge)}.'),
        if (admin) Buttons([
          if (p.status == 'active') TextButton(onPressed: () => _ask(context, title: 'Pause ${p.name}?', yes: 'Pause it',
            text: 'No new shares are asked for until you resume. Shares already open stay open.', done: 'Paused.',
            run: (api) => api.setPlanActive(p.id, active: false)),
            child: Text('Pause', semanticsLabel: 'Pause ${p.name}'))
          else if (!archived) TextButton(onPressed: () => _ask(context, title: 'Resume ${p.name}?', yes: 'Resume it',
            text: 'Shares are asked for again from the next month.', done: 'Running again.',
            run: (api) => api.setPlanActive(p.id, active: true)),
            child: Text('Resume', semanticsLabel: 'Resume ${p.name}')),
          TextButton(onPressed: () => _ask(context, title: 'End ${p.name} for good?', yes: 'End it', danger: true,
            text: "Unpaid shares are no longer asked for. Money already paid stays in the group's wallet. This cannot be "
              'undone.', done: 'The plan has ended.', run: (api) => api.cancelPlan(p.id)),
            child: Text('End plan', semanticsLabel: 'End ${p.name}')),
        ]),
      ],
    ]),
  ]);
}
