import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'deal_screen.dart';
import 'kit.dart';
import 'listing_screen.dart';
import 'lookthenpay_api.dart';
import 'lookthenpay_open.dart';
import 'lookthenpay_words.dart';
import 'money_text.dart';
import 'paged_list.dart';
import 'prints.dart' show keepFile;

/// One purchase, for its buyer or its seller: the next step, the result of the check, and the story so far.
class PurchaseScreen extends StatelessWidget {
  const PurchaseScreen({super.key, required this.purchaseId});

  final String purchaseId;

  @override
  Widget build(BuildContext context) =>
    FeatureGate(feature: Feature.lookThenPay, title: 'Look Then Pay', child: _PurchasePage(purchaseId));
}

class _PurchasePage extends StatefulWidget {
  const _PurchasePage(this.id);

  final String id;

  @override
  State<_PurchasePage> createState() => _PurchasePageState();
}

class _PurchasePageState extends State<_PurchasePage> with WidgetsBindingObserver {
  final _page = GlobalKey<PageLoaderState<(Purchase, String)>>();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  /// Back from the website or another app: the purchase may have moved on.
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _page.currentState?.reload();
  }

  @override
  Widget build(BuildContext context) {
    final s = AgoraScope.of(context);
    final api = LookThenPayApi(s.agora.http);
    final names = Names(s);
    return Scaffold(appBar: AppBar(title: const Text('Purchase')), body: PageLoader<(Purchase, String)>(key: _page,
      load: () async {
        final p = await api.purchase(widget.id);
        return (p, await names.of(p.otherId));
      },
      builder: (context, data, reload) {
        final (p, name) = data;
        final next = purchaseNext(p, name == Names.unknown ? p.buying ? 'the seller' : 'the buyer' : name);
        final paid = p.money == 'held' || p.state == 'exchange_failed';
        final deal = s.launchFeatures.isOn(Feature.escrow) ? p.dealId : null;
        final price = moneyText(p.price, p.currency);
        Future<void> act(Future<void> Function() run) async {
          try {
            await run();
          } finally {
            await reload();
          }
        }
        return [
          MoneySection(children: [
            Semantics(header: true, child: Text(p.title, style: Theme.of(context).textTheme.titleLarge)),
            Text(price, style: Theme.of(context).textTheme.titleMedium),
            Wrap(children: [StateTag(purchaseStatus(p))]),
            NameText(names: names, id: p.otherId, before: p.buying ? 'Seller: ' : 'Buyer: ', link: true),
          ]),
          NextCard(title: next.title, text: next.text, mine: purchaseYourTurn(p), children: [
            if (p.next == 'hand_over') const OnTheWebsite('Handing over is done on the Agora website: choose the file there '
              'and it is encrypted before it is sent.'),
            if (p.next == 'pay') const OnTheWebsite('Paying is done on the Agora website. This page then shows the next '
              'step.'),
            if (p.next == 'wait_for_payment') const OnTheWebsite('To be paid you need a payout account. It is set up on the '
              'Agora website.'),
            if (p.next == 'check' || p.next == 'retry') Buttons([FilledButton(
              onPressed: () => askFirst(context, title: p.next == 'retry' ? 'Try the release again?' : 'Check the claims?',
                yes: p.next == 'retry' ? 'Try again' : 'Check and settle', body: (_, _) => [Text(p.next == 'retry'
                  ? 'The payment and the file are released together.'
                  : 'This settles the purchase: the payment is released if every claim passes, and returned if one fails. '
                    'It cannot be undone. A large file can take some minutes.')],
                run: () => act(() => api.check(p.id))),
              child: Text(p.next == 'retry' ? 'Try the release again' : 'Check the claims'))]),
            if (p.next == 'download') _Receive(p, api: api, reload: reload),
            if (p.next == 'wait_for_decision' && deal != null) Buttons([FilledButton(
              onPressed: () => openScreen(context, DealScreen(dealId: deal)), child: const Text('Open the deal'))]),
          ]),
          MoneySection(title: p.results.isEmpty ? 'What is checked' : 'The result of the check', glyph: 'verify',
            children: [ClaimList(p.claims, results: p.results)]),
          MoneySection(title: 'Progress', children: [Timeline(purchasePath(p))]),
          MoneySection(title: 'Details', children: [
            Fact('File', [p.fileName, if (p.fileSize > 0) fileSizeText(p.fileSize)].where((x) => x.isNotEmpty)
              .join(' · ')),
            if (p.licence.isNotEmpty) Fact('What the buyer may do with it', p.licence),
            if (deal != null || p.canStop || p.next == 'done') Buttons([
              if (deal != null && p.next != 'wait_for_decision') TextButton(
                onPressed: () => openScreen(context, DealScreen(dealId: deal)), child: const Text('Open the deal')),
              if (p.buying && const ['cancelled', 'expired'].contains(p.state)) TextButton(
                onPressed: () => openScreen(context, ListingScreen(listingId: p.listingId)),
                child: const Text('Go to the listing')),
              if (p.canStop) OutlinedButton(
                onPressed: () => askFirst(context, title: paid ? 'Stop and return the money?' : 'Cancel this purchase?',
                  yes: paid ? 'Stop and refund' : 'Cancel it', no: 'Keep it', danger: true, body: (_, _) => [Text(paid
                    ? 'The buyer gets $price back and the file is erased. This cannot be undone.'
                    : 'Nothing has been paid. Any file that was handed over is erased. This cannot be undone.')],
                  run: () => act(() => api.stop(p.id))),
                child: Text(paid ? 'Stop and return the money' : 'Cancel this purchase')),
            ]),
          ]),
        ];
      }));
  }
}

/// Downloads the encrypted file, opens it on this phone, compares it with what was checked, and saves it.
class _Receive extends StatefulWidget {
  const _Receive(this.p, {required this.api, required this.reload});

  final Purchase p;
  final LookThenPayApi api;
  final Future<void> Function() reload;

  @override
  State<_Receive> createState() => _ReceiveState();
}

class _ReceiveState extends State<_Receive> {
  String? _step, _problem;

  void _say(String? step) {
    if (mounted) setState(() => _step = step);
  }

  Future<void> _go() async {
    if (_step != null) return;
    final p = widget.p, api = widget.api;
    setState(() { _problem = null; _step = 'Downloading the encrypted file…'; });
    try {
      final key = await api.key(p.id);
      final locked = await api.file(p.id);
      _say('Opening it and comparing it with the checked file…');
      final plain = await openInBackground(locked, key, p.sha256);
      _say('Choose where to keep it…');
      final kept = await keepFile(safeFileName(p.fileName), plain);
      // Backed out of saving: nothing was received, and the seller's record must not say so.
      if (!kept) return;
      await api.received(p.id);
      if (mounted) showAgoraSnack(context, 'Saved. It is exactly the file that was checked.');
      await widget.reload();
    } on WrongFile catch (e) {
      _problem = e.text;
    } catch (e) {
      _problem = friendlyError(e);
    } finally {
      _say(null);
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = widget.p;
    if ((p.packageSize > 0 ? p.packageSize : p.fileSize) > maxOnPhone) {
      return OnTheWebsite('This file has ${fileSizeText(p.fileSize)}, too much to open on a phone. Save it on a computer, '
        'on the Agora website.');
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      if (_step != null) Semantics(liveRegion: true, child: Text(_step!)),
      if (_problem != null) ProblemText(_problem!),
      FilledButton(onPressed: _step != null ? null : _go,
        child: Text(_step != null ? 'Working…' : p.downloaded ? 'Save it again' : 'Save the file')),
    ]);
  }
}
