/// The member's side: seat invitations, intro requests, raised hands and what they agreed to be asked about.
library;

import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'api/business_api.dart';
import 'business_home.dart';
import 'business_org.dart';
import 'widgets.dart';

const _introStatus = {'pending': 'Waiting for your answer', 'accepted': 'Accepted', 'declined': 'Declined'};
const _handStatus = {'pending': 'Waiting for their answer', 'accepted': 'Accepted', 'declined': 'Declined'};

class MyBusinessTab extends StatefulWidget {
  const MyBusinessTab({super.key});

  @override
  State<MyBusinessTab> createState() => _MyBusinessTabState();
}

class _MyBusinessTabState extends State<MyBusinessTab> {
  @override
  Widget build(BuildContext context) => LoadList<MyBusiness>(load: () => businessApi(context).me(),
    builder: (context, me, reload) {
      final api = businessApi(context);
      Future<void> confirm(String title, String action, Future<void> Function() run,
          {String? body, bool danger = false}) async {
        if (await confirmAndRun(context, title: title, body: body, action: action, danger: danger, run: run)) {
          await reload();
        }
      }
      Widget chat(String? id) => OutlinedButton(onPressed: () => AgoraScope.of(context).push.openChat(id),
        child: const Text('Open the chat'));
      return [
        if (me.seats.isNotEmpty) const Heading('Your organisations'),
        for (final s in me.seats) Box(children: [
          Text(s.name, style: Theme.of(context).textTheme.titleSmall),
          Muted(s.accepted ? 'You are ${s.role == 'member' ? 'a member' : s.role == 'admin' ? 'an admin'
            : 'the owner'}' : 'Invited as ${s.role == 'admin' ? 'an admin' : 'a member'}'),
          Buttons([
            if (!s.accepted) FilledButton(onPressed: () => confirm('Join ${s.name}?', 'Join',
              () => api.answerSeat(s.seatId, true), body: 'The team sees your name. Hands you raised on their briefs '
              'are withdrawn.'), child: const Text('Accept seat')),
            if (!s.accepted) OutlinedButton(onPressed: () => confirm('Decline the seat at ${s.name}?', 'Decline',
              () => api.answerSeat(s.seatId, false)), child: const Text('Decline')),
            TextButton(onPressed: () => push(context, OrgScreen(slug: s.slug)),
              child: Text('Open page', semanticsLabel: 'Open the page of ${s.name}')),
          ]),
        ]),
        const Muted(orgToolsOnTheWeb),
        Buttons([OutlinedButton(onPressed: () async {
          await push(context, const JoinTeamScreen());
          await reload();
        }, child: const Text('Join with an invite'))]),
        const Heading('Intro requests'),
        if (me.intros.isEmpty) const Muted('No intro requests.'),
        for (final i in me.intros) Box(children: [
          Text('${i.org}${i.verified ? ' (verified)' : ''}', style: Theme.of(context).textTheme.titleSmall),
          Muted('${categories[i.category] ?? i.category} · ${_introStatus[i.status] ?? i.status}'),
          Text(i.message),
          if (i.status == 'pending' && !i.open) const Muted('This request is no longer open.'),
          Buttons([
            if (i.status == 'pending' && i.open) FilledButton(onPressed: () => confirm('Accept this intro?',
              'Accept and open a chat', () => api.answerIntro(i.id, true),
              body: 'A direct chat opens and they see your name as it appears in chat.'),
              child: Text('Accept', semanticsLabel: 'Accept the intro from ${i.org}')),
            if (i.status == 'pending') OutlinedButton(onPressed: () => confirm('Decline this intro?', 'Decline',
              () => api.answerIntro(i.id, false)),
              child: Text('Decline', semanticsLabel: 'Decline the intro from ${i.org}')),
            if (i.conversationId != null) chat(i.conversationId),
            if (i.slug != null && !me.muted.any((m) => m.$1 == i.slug)) TextButton(onPressed: () => confirm(
              'Mute ${i.org}?', 'Mute', () => api.mute(i.slug!, true),
              body: 'No more intro requests from them. They are not told.'), child: Text('Mute ${i.org}')),
          ]),
          ReportContent('business:intro', i.id, 'this intro request'),
        ]),
        const Heading('Your raised hands'),
        if (me.hands.isEmpty) const Muted('You have not raised your hand on any brief.'),
        for (final h in me.hands) Box(children: [
          Text(h.brief, style: Theme.of(context).textTheme.titleSmall),
          Muted('${h.org} · ${_handStatus[h.status] ?? h.status}'),
          Buttons([
            if (h.conversationId != null) chat(h.conversationId),
            if (h.slug != null) TextButton(onPressed: () => push(context, OrgScreen(slug: h.slug!)),
              child: Text(h.org, semanticsLabel: 'Open the page of ${h.org}')),
            TextButton(onPressed: () => confirm('Take back your hand and your note?', 'Withdraw',
              () => api.withdrawHand(h.id), danger: true),
              child: Text('Withdraw', semanticsLabel: 'Withdraw your hand on ${h.brief}')),
          ]),
        ]),
        _Contact(key: ValueKey('${(me.categories.toList()..sort()).join(',')}|${me.paused}'), me: me, reload: reload),
      ];
    });
}

class _Contact extends StatefulWidget {
  const _Contact({super.key, required this.me, required this.reload});

  final MyBusiness me;
  final Future<void> Function() reload;

  @override
  State<_Contact> createState() => _ContactState();
}

class _ContactState extends State<_Contact> with Busy<_Contact> {
  late final Set<String> _wanted = {...widget.me.categories};

  @override
  Widget build(BuildContext context) {
    final api = businessApi(context);
    final me = widget.me;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const Heading('Organisations may send me intro requests about'),
      const Muted('Off unless you tick something. Organisations can never search for you or see these settings.'),
      for (final e in categories.entries) CheckboxListTile(key: Key('optin-${e.key}'), contentPadding: EdgeInsets.zero,
        controlAffinity: ListTileControlAffinity.leading, title: Text(e.value), value: _wanted.contains(e.key),
        onChanged: (v) => setState(() => v == true ? _wanted.add(e.key) : _wanted.remove(e.key))),
      Buttons([
        FilledButton(onPressed: busy ? null : () async {
          if (await act(() => api.setOptIn(_wanted), doing: 'save that', done: 'Saved')) await widget.reload();
        }, child: const Text('Save')),
        OutlinedButton(onPressed: () async {
          if (await confirmAndRun(context, title: 'Stop all business intros?', action: 'Stop all', danger: true,
              body: 'Waiting requests are declined too.', run: api.stopAll)) {
            await widget.reload();
          }
        }, child: const Text('Stop all business intros')),
      ]),
      for (final (slug, name) in me.muted) ActionRow(title: Text(name), subtitle: const Text('Muted'), actions: [
        TextButton(onPressed: busy ? null : () async {
          await act(() => api.mute(slug, false), doing: 'unmute them');
          await widget.reload();
        }, child: Text('Unmute', semanticsLabel: 'Unmute $name'))]),
    ]);
  }
}

/// Take a team seat with the invite link or code someone sent. The code is only sent to Agora, in the request body.
class JoinTeamScreen extends StatefulWidget {
  const JoinTeamScreen({super.key});

  /// The code in a pasted `…/business/join#code` link, or the text itself.
  static String codeOf(String pasted) => pasted.trim().split('#').last.trim();

  @override
  State<JoinTeamScreen> createState() => _JoinTeamScreenState();
}

class _JoinTeamScreenState extends State<JoinTeamScreen> with Busy<JoinTeamScreen> {
  final _text = TextEditingController();
  (String, String, String)? _found;  // code, organisation, role

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  Future<void> _check() async {
    final code = JoinTeamScreen.codeOf(_text.text);
    if (code.length < 10) {
      showAgoraSnack(context, 'That is not a whole invite link or code.');
      return;
    }
    await act(() async {
      final (org, role) = await businessApi(context).peekInvite(code);
      _found = (code, org, role);
    }, doing: 'open the invite');
  }

  Future<void> _join(String code) async {
    String? slug;
    if (await act(() async => slug = await businessApi(context).redeemInvite(code), doing: 'join') && mounted) {
      await Navigator.of(context).pushReplacement(MaterialPageRoute<void>(builder: (_) => OrgScreen(slug: slug!)));
    }
  }

  @override
  Widget build(BuildContext context) {
    final found = _found;
    return ModuleGate(feature: Feature.business, title: 'Join a team', child: Scaffold(
      appBar: AppBar(title: const Text('Join a team')),
      body: Body([
        field(_text, 'Invite link or code', max: 300, key: const Key('join-code'),
          onChanged: (_) => setState(() => _found = null)),
        if (found == null) Buttons([FilledButton(onPressed: busy || _text.text.trim().isEmpty ? null : _check,
          child: const Text('Check the invite'))])
        else ...[
          Note('${found.$2} invited you to join as ${found.$3 == 'admin' ? 'an admin' : 'a member'}. The team sees '
            'your name. Hands you raised on their briefs are withdrawn.'),
          Buttons([
            FilledButton(onPressed: busy ? null : () => _join(found.$1), child: const Text('Join the team')),
            TextButton(onPressed: () => Navigator.pop(context), child: const Text('Not now')),
          ]),
        ],
      ])));
  }
}
