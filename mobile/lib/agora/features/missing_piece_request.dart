import 'package:material_ui/material_ui.dart';

import '../api/group_admin.dart' show PersonRow;
import '../api/agora_models.dart';
import '../screens/profile.dart' show ProfileScreen;
import '../screens/requests.dart' show RequestsPage;
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'feature_forms.dart';
import 'feature_parts.dart';
import 'missing_piece_api.dart';

const pieceOffers = {'acknowledgement': 'A thank-you in the paper', 'coauthorship': 'Co-authorship, if it fits',
  'skill_swap': 'Help in return', 'paid': 'Payment'};
const _outcomes = {'solved': 'It is solved', 'partly': 'It helped, partly', 'not_solved': 'It did not work'};
const _mine = {'pinged': 'Waiting for you', 'helping': 'You offered to help', 'declined': 'You said no',
  'referred': 'You suggested someone', 'withdrawn': 'You took your offer back'};

String pieceStatus(PieceRequest r) => (r.mine ? null : _mine[r.myStatus]) ?? switch (r.status) {
  'open' => 'Open', 'resolved' => 'Solved', 'expired' => 'Closed after 60 days', _ => 'Closed'};

String pieceMeta(PieceRequest r) => [if (!r.mine) r.authorName, agoWords(r.createdAt), if (r.field.isNotEmpty) r.field,
  if (r.groupName != null) 'for ${r.groupName}',
  if (r.mine) r.onBoard ? 'on the open board' : 'only people we ask can see it'].join(' · ');

/// What someone who was asked (or found the request on the board) can do: help, say no, or suggest someone.
class PieceAnswers extends StatelessWidget {
  const PieceAnswers({super.key, required this.request, required this.onChanged, this.full = false});

  final PieceRequest request;
  final Future<void> Function() onChanged;

  /// On the request's own page: also change the note or take the offer back.
  final bool full;

  @override
  Widget build(BuildContext context) {
    final r = request, me = r.myStatus;
    if (!r.open || me == 'withdrawn') return const SizedBox.shrink();
    final api = AgoraScope.of(context).features.missingPiece;

    Future<void> help() async {
      final sent = await writeText(context, title: 'Offer to help', label: 'Note (optional)', maxLength: 2000,
        intro: '${r.authorName} sees your name and this note, and can then send you a connect request or invite you to '
          'a group.',
        initial: r.myNote, hint: 'What you could do, or a first idea', action: me == 'helping' ? 'Save note' : 'Offer to help',
        run: (note) => api.help(r.id, note));
      if (!sent || !context.mounted) return;
      showAgoraSnack(context, me == 'helping' ? 'Note saved.' : 'Thank you. They can now see your offer.');
      await onChanged();
    }

    Future<void> refer() async {
      final agora = AgoraScope.of(context).agora;
      final who = await chooseOne<PersonRow>(context, title: 'Suggest someone',
        intro: 'Pick one of your connections. We ask them the same way we asked you, if they accept such questions. '
          'They see the whole request and that you suggested them.',
        load: () async => [for (final p in await agora.groupAdmin.connections()) if (p.userId != r.authorId) p],
        label: (p) => p.displayName, empty: 'You have no connections to suggest yet.');
      if (who == null || !context.mounted) return;
      if (await act(context, () => api.refer(r.id, who.userId), done: 'We asked ${who.displayName}.')) await onChanged();
    }

    return Buttons([
      if (me != 'helping') FilledButton(onPressed: help,
        child: Text(me == 'declined' || me == 'referred' ? 'I can help after all' : 'I can help')),
      if (me == 'helping' && full) OutlinedButton(onPressed: help, child: const Text('Change my note')),
      if (me == 'pinged') BusyButton('Not for me', onPressed: () async {
        if (await act(context, () => api.decline(r.id), done: 'Thanks. They see how many said no, not who.')) {
          await onChanged();
        }
      }),
      if (me != null) TextButton(onPressed: refer, child: const Text('Suggest someone')),
      if (me == 'helping' && full) TextButton(child: const Text('Take my offer back'), onPressed: () async {
        final done = await confirmAndRun(context, title: 'Take your offer back?',
          body: 'You cannot offer again for this request.', action: 'Take it back', danger: true,
          run: () => api.decline(r.id));
        if (done) await onChanged();
      }),
    ]);
  }
}

/// One request: the author sees who offered; someone who was asked can answer.
class PieceRequestScreen extends StatelessWidget {
  const PieceRequestScreen({super.key, required this.requestId});

  final String requestId;

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).features.missingPiece;
    return Scaffold(appBar: AppBar(title: const Text('Request')), body: AgoraLoader<(PieceRequest, List<PieceHelper>)>(
      missing: 'This request is closed, or it was never shared with you.',
      load: () async {
        final r = await api.request(requestId);
        return (r, r.mine ? await api.helpers(requestId) : const <PieceHelper>[]);
      },
      builder: (context, data, reload) {
        final (r, helpers) = data;
        return ListView(physics: const AlwaysScrollableScrollPhysics(), padding: const EdgeInsets.symmetric(vertical: 8),
          children: [
            Panel(title: r.title, children: [
              Tags([Tag(pieceStatus(r), strong: true)]),
              if (!r.mine) PersonRowTile(userId: r.authorId, name: r.authorName, subtitle: 'Needs a missing piece'),
              Quiet(pieceMeta(r)),
              if (r.description.isEmpty) const Quiet('No details were added.') else ReadText(r.description),
              Tags([for (final s in r.skills) Tag(s)], label: 'Skills needed'),
              Facts([('In return', [for (final o in r.offers) ?pieceOffers[o]].join(', '))]),
              ReportContent('missingpiece:request', r.id, 'this request', mine: r.mine),
            ]),
            if (r.mine) ..._author(context, r, helpers, reload) else ..._helper(context, r, reload),
          ]);
      }));
  }

  List<Widget> _author(BuildContext context, PieceRequest r, List<PieceHelper> helpers, Future<void> Function() reload) => [
    Panel(title: 'So far', children: [
      Text('${r.asked} asked · ${r.helping} offered to help · ${r.declined} said no'),
      if (!r.open) Facts([('Did it work?', _outcomes[r.outcome] ?? 'You did not say'), ('Who helped', r.helperName),
        ('The answer', r.note), ('Why it closed', r.status == 'expired' ? 'It was open for 60 days' : null)]),
    ]),
    const SectionTitle('People who offered to help'),
    if (helpers.isEmpty) EmptyNote(title: 'No offer yet', text: r.open
      ? 'You get a notification as soon as someone offers, and after three days we ask a few more people.'
      : 'Nobody offered while it was open.'),
    for (final h in helpers) _HelperPanel(request: r, helper: h, onChanged: reload),
    if (r.open) Padding(padding: const EdgeInsets.all(12), child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const Quiet('Found your answer, or no longer need it?'),
      OutlinedButton(child: const Text('Close this request'), onPressed: () async {
        final closed = await openScreen<Object?>(context, ClosePieceScreen(request: r, helpers: helpers));
        if (closed == true && context.mounted) {
          showAgoraSnack(context, 'Closed.');
          await reload();
        }
      }),
    ])),
  ];

  List<Widget> _helper(BuildContext context, PieceRequest r, Future<void> Function() reload) => [
    Panel(title: 'Your answer', children: [
      if (r.why.isNotEmpty && r.source != 'board')
        Quiet('Why you: ${r.why}${r.referredBy == null ? '' : ' (${r.referredBy})'}'),
      if (r.myStatus != null && r.myStatus != 'pinged') Text('${_mine[r.myStatus] ?? 'You answered'}.'),
      if (r.myStatus == 'helping' && r.open)
        Quiet('${r.authorName} can now send you a connect request or add you to a group.'),
      Facts([('Your note', r.myNote)]),
      if (r.open) PieceAnswers(request: r, onChanged: reload, full: true)
      else const Text('This request is closed. Thank you for looking.'),
      if (r.myStatus == 'pinged') const Quiet('Saying no is fine. How often we ask you is in Missing Piece, Settings.'),
    ]),
    Padding(padding: const EdgeInsets.symmetric(horizontal: 12), child: Align(
      alignment: AlignmentDirectional.centerStart, child: TextButton(
        onPressed: () => openScreen<void>(context, ProfileScreen(userId: r.authorId)),
        child: const Text('Something wrong? Report or block from their profile')))),
  ];
}

class _HelperPanel extends StatelessWidget {
  const _HelperPanel({required this.request, required this.helper, required this.onChanged});

  final PieceRequest request;
  final PieceHelper helper;
  final Future<void> Function() onChanged;

  @override
  Widget build(BuildContext context) {
    final r = request, h = helper;
    final s = AgoraScope.of(context);
    final api = s.features.missingPiece;

    Future<void> connect() async {
      String draft;
      try {
        draft = await api.connectDraft(r.id, h.userId);
      } catch (_) {
        draft = ''; // The note is only a head start.
      }
      if (!context.mounted) return;
      final sent = await writeText(context, title: 'Connect with ${h.name}', label: 'Note', maxLength: 600,
        intro: 'When they accept, a private chat opens for the two of you.', initial: draft, action: 'Send request',
        run: (note) => api.connect(r.id, h.userId, note));
      if (!sent || !context.mounted) return;
      showAgoraSnack(context, 'Request sent.');
      await onChanged();
    }

    Future<void> invite() async {
      final group = await chooseOne<AgoraGroup>(context, title: 'Invite ${h.name} to a group',
        intro: 'They get an invitation and join only if they accept it.',
        load: () async => [for (final g in await s.agora.myGroups()) if (g.isAdmin) g], label: (g) => g.name,
        empty: 'You do not run a group yet. Start one in Groups, then come back.');
      if (group == null || !context.mounted) return;
      await act(context, () => api.invite(r.id, h.userId, group.id), done: 'Invitation to ${group.name} sent to ${h.name}.');
    }

    return Panel(children: [
      PersonRowTile(userId: h.userId, name: h.name, subtitle: switch (h.source) {
        'board' => 'Found it on the open board',
        'referral' => 'Suggested by ${h.referredBy ?? 'someone we asked'}',
        _ => h.why}),
      Words(h.note),
      if (h.note.isNotEmpty) ReportContent('missingpiece:reply', h.replyId, 'this note'),
      Buttons([
        switch (h.connection) {
          'connected' => FilledButton(child: const Text('Open the chat'), onPressed: () => act(context, () async {
            final people = await s.agora.groupAdmin.connections();
            final chat = [for (final p in people) if (p.userId == h.userId) ?p.conversationId].firstOrNull;
            if (chat != null) {
              s.push.openChat(chat);
            } else if (context.mounted) {
              await openScreen<void>(context, ProfileScreen(userId: h.userId));
            }
          }, doing: 'open the chat')),
          'pending' => OutlinedButton(onPressed: () => openScreen<void>(context, const RequestsPage(initialTab: 1)),
            child: const Text('Connect request waiting')),
          _ => FilledButton(onPressed: connect, child: const Text('Connect')),
        },
        OutlinedButton(onPressed: invite, child: const Text('Invite to a group')),
      ]),
    ]);
  }
}

/// Close: did it work, who helped, and a line for the author's own records.
class ClosePieceScreen extends StatefulWidget {
  const ClosePieceScreen({super.key, required this.request, required this.helpers});

  final PieceRequest request;
  final List<PieceHelper> helpers;

  @override
  State<ClosePieceScreen> createState() => _ClosePieceScreenState();
}

class _ClosePieceScreenState extends State<ClosePieceScreen> {
  final _note = TextEditingController();
  late String _outcome = widget.helpers.isEmpty ? 'not_solved' : 'solved';
  late String _who = widget.helpers.length == 1 ? widget.helpers.first.userId : '';

  @override
  void dispose() {
    _note.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormPage(title: 'Close this request', action: 'Close request', busy: 'Closing…',
    run: () async {
      await AgoraScope.of(context).features.missingPiece.close(widget.request.id, outcome: _outcome,
        helperId: _outcome == 'not_solved' || _who.isEmpty ? null : _who, note: _note.text.trim());
      return true;
    },
    children: [
      const Text('Nobody else is asked after this. You cannot open it again.'),
      const SectionTitle('Did it work?'),
      RadioGroup<String>(groupValue: _outcome, onChanged: (v) => setState(() => _outcome = v ?? _outcome),
        child: Column(children: [for (final o in _outcomes.entries) RadioListTile<String>(value: o.key,
          contentPadding: EdgeInsets.zero, title: Text(o.value))])),
      if (widget.helpers.isNotEmpty && _outcome != 'not_solved') Choice<String>(label: 'Who helped?', value: _who,
        options: {'': 'Nobody here', for (final h in widget.helpers) h.userId: h.name},
        helper: _who.isEmpty ? 'Pick the person who made the difference, if there was one.' : 'We thank them for you.',
        onChanged: (v) => setState(() => _who = v)),
      Field(label: 'What was the answer? (optional, only you see it)', controller: _note, maxLength: 2000, lines: 3),
    ]);
}
