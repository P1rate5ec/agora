import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import '../widgets/report_content.dart';
import 'api.dart';
import 'clean_title.dart';
import 'files.dart';
import 'models.dart';
import 'proof.dart' show fileName;
import 'record.dart' show VisibilityScreenFor;
import 'registry.dart';
import 'registry_forms.dart';
import 'title_forms.dart';
import 'widgets.dart';

/// One title with shares: confirm, sources, terms, disputes, transfers and the trail.
class TitleScreen extends StatelessWidget {
  const TitleScreen({super.key, required this.titleId});
  final String titleId;

  @override
  Widget build(BuildContext context) => IpGate(module: 'ipregistry', title: 'Title', builder: (context) {
    final api = ipApi(context);
    return Scaffold(appBar: AppBar(title: const Text('Title')), body: AgoraLoader<(Json, Json, String, List<Json>)>(
      load: () async => (await api.title(titleId), await api.ipSettings(), (await api.me()).id,
        await api.titleChanges(titleId)),
      builder: (context, data, reload) => Body(_content(context, api, data.$1, data.$2, data.$3, data.$4, reload))));
  });

  List<Widget> _content(BuildContext context, IpApi api, Json t, Json settings, String me, List<Json> changes,
      Future<void> Function() reload) {
    final owners = objList(t['owners']);
    final isOwner = boolean(t['is_owner']), isParty = boolean(t['is_party']), answer = boolean(t['my_answer_needed']);
    final disputed = t['status'] == 'disputed';
    final title = str(t['title']);
    final warning = str(settings['disclosure_warning']);
    final mine = owners.where((o) => o['user_id'] == me);
    final terms = t['terms'] == null ? null : obj(t['terms']);
    final versions = objList(t['versions']);
    final sources = objList(t['derived_from']);
    final contributors = strList(t['contributor_ids']);
    final canDelete = boolean(t['is_creator']) && !disputed && strList(t['cosigned_by']).every((u) => u == me);

    Future<void> run(Future<Object?> Function() f, String done) async {
      if (await act(context, f, done: done)) await reload();
    }
    Future<void> open(Widget w) async {
      if (await push<bool>(context, w) == true) await reload();
    }
    Future<void> confirm(String question, String action, Future<Object?> Function() f, {String? body, bool danger = false,
        bool leave = false}) async {
      if (await confirmAndRun(context, title: question, body: body, action: action, danger: danger, run: f) && context.mounted) {
        leave ? Navigator.pop(context) : await reload();
      }
    }

    return [
      if (answer) Panel(title: 'Your answer', children: [
        NextLine('${str(t['created_by_name'])} lists you here${mine.isEmpty ? '' : ' with a share of ${percent(mine.first['share_bps'])}%'}. '
          'Check the shares, the sources and the terms below. Then confirm, take your name off, or dispute it.'),
        ButtonRow([
          FilledButton(key: const Key('cosign'), child: const Text('Confirm'), onPressed: () => confirm(
            'Confirm that this page is right as it stands now?', 'Confirm', () => api.cosign(titleId))),
          OutlinedButton(key: const Key('title-leave'), child: const Text('Take my name off'), onPressed: () => confirm(
            'Take your name off?', 'Take it off', () => api.leaveTitle(titleId),
            body: 'Your share stays on the page without a name.', danger: true, leave: true)),
        ]),
      ]),
      for (final c in changes.where((c) => c['status'] == 'open'))
        ChangeCard(change: c, warning: warning, meId: me, onDone: reload),
      Panel(title: title, children: [
        titleState(t),
        if (integer(t['awaiting_count']) > 0 && isParty && !answer) NextLine(
          'Waiting for ${strList(t['awaiting_cosign']).map((u) => who(t['people'], u, 'someone')).join(', ')} to confirm.'),
        if (disputed) NextLine('Someone on this page does not agree with it. ${boolean(t['i_object'])
          ? 'You can withdraw your objection when it is settled.' : 'Until it is settled, shares cannot change.'}'),
        Fact('Kind', itemLabels[t['item_kind']] ?? str(t['item_kind'])),
        Fact('Made by', '${boolean(t['is_creator']) ? 'You' : str(t['created_by_name'])}, ${day(t['created_at'])}'),
        if (isParty) Fact('Who can see it', '${visibilityLabels[t['visibility']] ?? t['visibility']}'
          '${boolean(t['patent_safe']) ? '. Patent-safe mode is on' : ''}'),
        if (str(t['ownership_basis']).isNotEmpty) Fact('Reason given', str(t['ownership_basis'])),
        if (isOwner) SwitchListTile(key: const Key('patent-safe'), contentPadding: EdgeInsets.zero,
          title: const Text('Patent-safe mode'), subtitle: const Text('Ask again every time before this becomes public.'),
          value: boolean(t['patent_safe']), onChanged: (v) => run(() => api.editTitle(titleId, {'patent_safe': v}), 'Saved')),
        ButtonRow([
          if (isOwner) ...[
            OutlinedButton(key: const Key('title-version'), child: const Text('Add a new version'), onPressed: () => open(
              NewVersionScreen(hint: 'Everyone listed is asked to confirm again, because they confirmed the earlier file.',
                add: (sha, n) => api.addTitleVersion(titleId, sha, n)))),
            OutlinedButton(key: const Key('title-see'), child: const Text('Who can see it'), onPressed: () => open(
              VisibilityScreenFor(was: str(t['visibility']), groupId: strOrNull(t['group_id']), warning: warning,
                fixedGroup: str(t['group_id']), save: (v) async {
                  final out = await api.editTitle(titleId, {'visibility': v.visibility,
                    if (v.visibility == 'public' && t['visibility'] != 'public') 'acknowledge_disclosure': v.understood});
                  if (context.mounted && obj(out['change'])['status'] == 'open') {
                    showAgoraSnack(context, 'Sent to the other owners. It stays as it is until they agree.');
                  }
                  return null;
                }))),
          ],
          if (ipFeatureOn(context, 'cleantitle')) OutlinedButton(key: const Key('title-check'),
            child: const Text('Check the sources'), onPressed: () => push<void>(context, NewCheckScreen(itemId: titleId))),
        ]),
      ]),
      Panel(title: 'Claimed shares', children: [
        for (final o in owners) ...[
          Text('${percent(o['share_bps'])}% ${o['user_id'] == me ? 'You' : str(o['display_name'], str(o['name']))}'
            '${str(o['basis']).isEmpty ? '' : ' · ${o['basis']}'}'),
          personState(str(o['state'])),
        ],
        if (contributors.isNotEmpty) Text('Also worked on it: ${contributors.map((u) => who(t['people'], u)).join(', ')}'),
        if (isOwner && !disputed) ButtonRow([
          OutlinedButton(key: const Key('title-shares'), child: const Text('Change the shares'),
            onPressed: () => open(SharesScreen(api: api, title: t))),
          OutlinedButton(key: const Key('title-transfer'), child: const Text('Give my share to someone'),
            onPressed: () => open(TransferScreen(api: api, titleId: titleId, meId: me,
              mine: mine.isEmpty ? 0 : integer(mine.first['share_bps'])))),
        ]),
      ]),
      Panel(title: 'Terms', children: [
        if (terms == null) const Text('No terms yet, so nobody can tell what they may do with it.')
        else ...[
          Text(str(terms['licence_name']), style: const TextStyle(fontWeight: FontWeight.bold)),
          Text(str(terms['summary'])),
          if (obj(terms['properties'])['field_of_use'] != null) Text('Field: ${obj(terms['properties'])['field_of_use']}'),
          if (obj(terms['properties'])['expires_on'] != null) Text('Until ${day(obj(terms['properties'])['expires_on'])}'),
          if (terms['custom_text'] != null || terms['text'] != null) ExpansionTile(tilePadding: EdgeInsets.zero,
            title: const Text('Read the terms'), children: [Text(str(terms['custom_text'] ?? terms['text']))]),
          small(context, 'These terms stay with the item when a share changes hands.'),
        ],
        if (isOwner) ButtonRow([OutlinedButton(key: const Key('title-terms'),
          child: Text(terms == null ? 'Attach terms' : 'Change the terms'),
          onPressed: () => open(TermsScreen(api: api, title: t, warning: warning)))]),
      ]),
      Panel(title: 'Built from', children: [
        if (sources.isEmpty) const Text('Nothing declared. If it uses other data, code or models, list them here.'),
        for (final e in sources) _source(context, api, e, isOwner, confirm),
        if (isOwner) ButtonRow([OutlinedButton(key: const Key('title-source'), child: const Text('Add a source'),
          onPressed: () => open(SourceScreen(api: api, title: t)))]),
      ]),
      if (versions.length > 1) Versions(versions),
      TrailPanel(key: ValueKey('${t['version']}-${t['status']}-${terms?['id']}-${sources.length}'), itemId: titleId,
        canExport: isParty, onExport: () => act(context, () async {
          await ipFiles.shareJson(fileName(title, '-timeline.json'), await api.exportTrail(titleId));
        })),
      Panel(title: 'Something wrong?', children: [
        if (boolean(t['i_object'])) ButtonRow([OutlinedButton(key: const Key('dispute-withdraw'),
          child: const Text('Withdraw my objection'), onPressed: () => confirm('Withdraw your objection?', 'Withdraw',
            () => api.withdrawDispute(titleId), body: 'The page goes back to its earlier status.'))])
        else if (isParty) ...[
          small(context, 'A dispute shows on the page and stops changes to the shares until it is settled. Agora does not '
            'decide who is right.'),
          ButtonRow([OutlinedButton(key: const Key('dispute'), child: const Text('Dispute this page'), onPressed: () async {
            final why = await askText(context, title: 'Dispute this page', label: 'What is not right?', action: 'Dispute',
              required: true, maxLength: 4000);
            if (why != null && context.mounted) await run(() => api.dispute(titleId, why), 'Dispute opened');
          })]),
        ] else ...[
          small(context, 'Tell the people on this page what you think is wrong. They see your name and your words. The page '
            'itself does not change.'),
          ButtonRow([OutlinedButton(key: const Key('object'), child: const Text('Object'), onPressed: () async {
            final why = await askText(context, title: 'Object', label: 'What is not right?', action: 'Send',
              required: true, maxLength: 4000);
            if (why != null && context.mounted) await run(() => api.object(titleId, why), 'Sent to the people on this page');
          })]),
        ],
        if (canDelete) ButtonRow([OutlinedButton(key: const Key('title-delete'), child: const Text('Delete this title'),
          onPressed: () => confirm('Delete it for good?', 'Delete', () => api.deleteTitle(titleId), danger: true, leave: true))]),
      ]),
      padded(ReportContent.any([
        ReportPart('ipregistry:title', titleId, 'this title', mine: isOwner),
        ReportPart('ipregistry:terms', strOrNull(terms?['id']), 'its terms', mine: isOwner),
        for (final e in sources) ReportPart('ipregistry:source', str(e['id']), 'a source it was built from', mine: isOwner),
      ])),
      padded(small(context, str(t['statement']))),
    ];
  }

  Widget _source(BuildContext context, IpApi api, Json e, bool isOwner,
      Future<void> Function(String, String, Future<Object?> Function(), {String? body, bool danger, bool leave}) confirm) {
    final parent = e['parent'] == null ? null : obj(e['parent']);
    final external = obj(e['external']);
    final name = str(parent?['title'] ?? external['name'] ?? external['url'], 'A source');
    final canOpen = boolean(parent?['visible']) && e['parent_title_id'] != null;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const SizedBox(height: 8),
      Text(name, style: const TextStyle(fontWeight: FontWeight.w600)),
      Text('${parent != null ? 'On Agora, with its own terms' : 'Licence: ${licenceName(e['licence'])}'}'
        '${boolean(e['has_consent_record']) ? ' · consent record linked' : ''}'),
      for (final u in [if (str(external['url']).isNotEmpty) str(external['url']), ...strList(e['evidence'])])
        SelectableText(u, minLines: 1),
      ButtonRow([
        if (canOpen) TextButton(onPressed: () => push<void>(context, TitleScreen(titleId: str(e['parent_title_id']))),
          child: Text('Open $name')),
        if (isOwner) TextButton(child: Text('Remove $name'), onPressed: () => confirm('Remove this source?', 'Remove',
          () => api.removeSource(titleId, str(e['id'])), body: 'The history still shows that it was once declared.',
          danger: true)),
      ]),
    ]);
  }
}
