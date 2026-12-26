import 'package:material_ui/material_ui.dart';

import '../../screens/profile.dart';
import '../../services.dart';
import '../../widgets/parts.dart';
import '../../widgets/report_content.dart';
import '../private/common.dart';
import 'client.dart';

String _status(String s) => switch (s) {
  'offered' => 'New', 'interested' => 'Waiting for the group’s terms', 'terms_proposed' => 'Terms to read',
  'agreed' => 'Agreed', 'declined' => 'You said no', 'closed' => 'Closed', 'ended' => 'Ended by the group',
  _ => 'Closed' };

/// Offers to finish stalled work, and the open board.
class HandoverOffersScreen extends StatelessWidget {
  const HandoverOffersScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final ho = HandoverClient(AgoraScope.of(context).agora.http);
    return LoadedPage<(List<FinishOffer>, List<Listing>)>(
      module: 'handover', title: 'Offers and open board',
      load: () async {
        final (offers, board) = await (ho.offers(), ho.board()).wait;
        return (offers, board);
      },
      builder: (context, data, reload) {
        final (offers, board) = data;
        final open = board.where((l) => l.myStatus == null || l.myStatus == 'offered').toList();
        return [
          Section(title: 'Offers for me', children: [
            if (offers.isEmpty) const Para('No offers yet. Look at the open board below.'),
            for (final (i, o) in offers.indexed) ...[
              if (i > 0) const Divider(),
              _Offer(key: ValueKey(o.id), o: o, ho: ho, reload: reload),
            ],
          ]),
          Section(title: 'Open board', children: [
            const Hint('Work that needs finishing. The group stays unnamed until you have agreed terms.'),
            if (open.isEmpty) const Para('Nothing on the board right now.'),
            for (final (i, l) in open.indexed) ...[
              if (i > 0) const Divider(),
              Text(l.teaser, style: const TextStyle(fontWeight: FontWeight.bold)),
              Hint('Credit offered: ${l.credit}'),
              Buttons([OutlinedButton(onPressed: () async {
                final done = await confirmAndRun(context, title: 'Offer to finish it?',
                  body: 'The group will see your name.', action: 'Yes, offer', problem: serverWords,
                  run: () => ho.offerToFinish(l.id));
                if (done) await reload();
              }, child: const Text('Offer to finish it'))]),
              ReportContent('handover:project', l.id, 'this project'),
            ],
          ]),
        ];
      });
  }
}

class _Offer extends StatefulWidget {
  const _Offer({super.key, required this.o, required this.ho, required this.reload});

  final FinishOffer o;
  final HandoverClient ho;
  final Future<void> Function() reload;

  @override
  State<_Offer> createState() => _OfferState();
}

class _OfferState extends State<_Offer> with Busy {
  String? _notice;

  Future<void> _act(Future<FinishOffer> Function() call) async {
    FinishOffer? next;
    if (!await run(() async => next = await call()) || !mounted) return;
    setState(() => _notice = next!.notice);
    await widget.reload();
  }

  Future<void> _ask(String title, String action, Future<FinishOffer> Function() call) async {
    FinishOffer? next;
    final done = await confirmAndRun(context, title: title, action: action, problem: serverWords,
      run: () async => next = await call());
    if (!done || !mounted) return;
    setState(() => _notice = next!.notice);
    await widget.reload();
  }

  @override
  Widget build(BuildContext context) {
    final o = widget.o;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Wrap(spacing: 8, runSpacing: 4, children: [
        Text(o.title ?? o.teaser, style: const TextStyle(fontWeight: FontWeight.bold)), Tag(_status(o.status))]),
      if (o.summary.isNotEmpty) Text(o.summary),
      Hint('Credit offered: ${o.credit}${o.groupName == null ? '' : ' · ${o.groupName}'}'),
      if (o.terms != null) ...[
        Hint(o.status == 'agreed' ? 'Agreed terms' : 'Terms offered to you'),
        Text(o.terms!),
      ],
      if (o.status == 'terms_proposed') const Hint('Accepting records these terms and shows you the project. It is not a legal contract or legal advice.'),
      if (o.status == 'agreed' && o.contactId != null) Buttons([OutlinedButton(
        onPressed: () => push(context, ProfileScreen(userId: o.contactId)),
        child: Text('Get in touch with ${o.contactName}'))]),
      if (_notice != null) Semantics(liveRegion: true, child: Para(_notice!)),
      Buttons([
        if (o.status == 'offered') ...[
          FilledButton(onPressed: busy ? null : () => _act(() => widget.ho.interest(o.id, true)),
            child: const Text('I am interested')),
          OutlinedButton(onPressed: busy ? null : () => _act(() => widget.ho.interest(o.id, false)),
            child: const Text('Not for me')),
        ],
        if (o.status == 'terms_proposed') ...[
          FilledButton(onPressed: () => _ask('Accept exactly the terms shown?', 'Yes, accept',
            () => widget.ho.answerTerms(o.id, true, o.termsVersion)), child: const Text('Accept these terms')),
          OutlinedButton(onPressed: busy ? null : () => _act(() => widget.ho.answerTerms(o.id, false, o.termsVersion)),
            child: const Text('Decline terms')),
        ],
        if (o.status == 'interested' || o.status == 'terms_proposed') TextButton(
          onPressed: () => _ask('Withdraw your interest?', 'Yes, withdraw', () => widget.ho.interest(o.id, false)),
          child: const Text('Step back')),
      ]),
      ReportContent('handover:agreement', o.id, 'this offer'),
      Problem(problem),
    ]);
  }
}
