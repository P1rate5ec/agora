/// An organisation's page and its briefs. Team tools and plans stay on the website.
library;

import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'api/business_api.dart';
import 'business_home.dart';
import 'widgets.dart';

const _reportReasons = ['impersonation', 'scam', 'spam', 'harassment', 'other'];

class OrgScreen extends StatelessWidget {
  const OrgScreen({super.key, required this.slug});

  final String slug;

  @override
  Widget build(BuildContext context) => ModuleGate(feature: Feature.business, title: 'Organisation', child: Builder(
    builder: (context) => Scaffold(appBar: AppBar(title: const Text('Organisation')),
      body: AgoraLoader<Org>(load: () => businessApi(context).org(slug),
        builder: (context, o, reload) => Body([
          Semantics(header: true, child: Text(o.name, style: Theme.of(context).textTheme.titleLarge)),
          Padding(padding: const EdgeInsets.only(top: 4), child: Wrap(spacing: 6, runSpacing: 4, children: [
            Tag(o.kind == 'business' ? 'Business' : 'Startup'), if (o.verified) const Tag('Verified', strong: true),
          ])),
          if (o.tagline.isNotEmpty) Text(o.tagline),
          if (o.about.isNotEmpty) ReadText(o.about),
          Muted([if (o.location.isNotEmpty) o.location, stages[o.stage] ?? o.stage, ...o.fields].join(' · ')),
          if (o.lookingFor.isNotEmpty)
            Muted('Looking for: ${o.lookingFor.map((c) => categories[c] ?? c).join(', ')}'),
          if (o.website.isNotEmpty) LinkText(o.website),
          if (o.myRole != null) const Note('You are on this team. Raised hands, briefs, the team and the plan are '
            'managed on the Agora website.'),
          const Heading('Open briefs'),
          if (o.briefs.isEmpty) const Muted('No open briefs.'),
          for (final b in o.briefs) BriefBox(key: ValueKey('${b.id}:${b.raised}'), brief: b, reload: reload,
            canRaise: o.myRole == null, showOrg: false),
          Buttons([TextButton(onPressed: () {
            final api = businessApi(context);
            reportDialog(context, reasons: _reportReasons, send: (r, d) => api.report(o.slug, r, d));
          }, child: const Text('Report this organisation'))]),
        ])))));
}

class BriefBox extends StatefulWidget {
  const BriefBox({super.key, required this.brief, required this.reload, this.canRaise = true, this.showOrg = true});

  final Brief brief;
  final Future<void> Function() reload;
  final bool canRaise, showOrg;

  @override
  State<BriefBox> createState() => _BriefBoxState();
}

class _BriefBoxState extends State<BriefBox> with Busy<BriefBox> {
  bool _raisedHere = false;

  Future<void> _raise() async {
    final api = businessApi(context);
    final note = await askText(context, title: 'Raise your hand', label: 'Note to them (optional)',
      action: 'Raise my hand', max: 2000, body: 'They see your pen name, your badges and this note, not your name '
        'or contact details. If they accept, a direct chat opens and they see your name as it appears in chat.');
    if (note == null || !mounted) return;
    if (await act(() => api.raiseHand(widget.brief.id, note), doing: 'raise your hand', done: 'Hand raised')
        && mounted) {
      setState(() => _raisedHere = true);
      await widget.reload();
    }
  }

  @override
  Widget build(BuildContext context) {
    final b = widget.brief;
    final raised = b.raised || _raisedHere;
    return Box(children: [
      Text(b.title, style: Theme.of(context).textTheme.titleSmall),
      Muted([categories[b.category] ?? b.category, if (b.remote) 'remote', if (b.matches) 'matches your fields']
        .join(' · ')),
      Text(b.body),
      if (b.compensation.isNotEmpty) Muted(b.compensation),
      if (b.yours) const Muted("This is your organisation's brief."),
      if (raised) const Muted('You raised your hand on this. Take it back under Intros & settings.'),
      Buttons([
        if (widget.canRaise && !b.yours && !raised) FilledButton(onPressed: busy ? null : _raise,
          child: Text('Interested', semanticsLabel: 'Interested in ${b.title}')),
        if (widget.showOrg && b.orgSlug != null) TextButton(onPressed: () async {
          await push(context, OrgScreen(slug: b.orgSlug!));
          await widget.reload();
        }, child: Text(b.orgName ?? 'Organisation')),
      ]),
      ReportContent('business:brief', b.id, 'this brief', mine: b.yours),
    ]);
  }
}
