import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../widgets/empty_note.dart';
import '../api/json_http.dart';
import '../widgets/loader.dart';
import 'api.dart';
import 'files.dart';
import 'models.dart';
import 'widgets.dart';

/// Who did what, as a statement for a paper, and (for group admins) which work earns which CRediT role.
class CreditTab extends StatefulWidget {
  const CreditTab({super.key, required this.groupId});
  final String groupId;

  @override
  State<CreditTab> createState() => _CreditTabState();
}

class _CreditTabState extends State<CreditTab> {
  String _picked = '', _mapKind = 'code';
  Set<String>? _roles;
  int _version = 0;

  static const _formats = {'text': 'Text', 'json': 'Data (JSON)', 'jats': 'For journals (JATS XML)'};

  @override
  Widget build(BuildContext context) {
    final api = ipApi(context);
    final group = widget.groupId;
    return AgoraLoader<(List<Json>, Json?, Json)>(key: ValueKey('$_version $_picked'),
      load: () async {
        final subjects = await api.subjects(group);
        final subject = _picked.isNotEmpty ? _picked : subjects.isEmpty ? '' : str(subjects.first['subject_id']);
        return (subjects, subject.isEmpty ? null : await api.credit(group, subject), await api.creditMapping(group));
      },
      builder: (context, data, _) {
        final (subjects, c, mapping) = data;
        final subject = str(c?['subject_id']);
        final authors = objList(c?['authors']);
        final unconfirmed = integer(c?['unconfirmed']), disputed = integer(c?['disputed']);
        final roles = _roles ??= {...strList(obj(mapping['mapping'])[_mapKind])};
        return Body([
          if (subjects.isEmpty) const EmptyNote(glyph: 'ledger', title: 'No credit to show yet',
            text: 'Log work first: the statement for your paper is made from it.')
          else PickTile(label: 'Project or paper', value: subject,
            options: {for (final s in subjects) str(s['subject_id']): str(s['label'])},
            onChanged: (v) => setState(() => _picked = v)),
          if (c != null) Panel(title: 'Contributor statement', children: [
            if (unconfirmed > 0 || disputed > 0) NextLine('${[
              if (unconfirmed > 0) '$unconfirmed ${unconfirmed == 1 ? 'entry is' : 'entries are'} not confirmed by anyone yet',
              if (disputed > 0) '$disputed ${disputed == 1 ? 'entry is' : 'entries are'} left out because someone objects',
            ].join(', and ')}. Settle that before you send the statement to a journal.'),
            if (authors.isEmpty) const Text('Every entry is disputed or taken back.'),
            for (final a in authors) Fact(str(a['name']),
              strList(a['roles']).isEmpty ? 'No role yet' : strList(a['roles']).join(', ')),
            small(context, 'Ask every author to read it before you submit.'),
            ButtonRow([
              OutlinedButton(key: const Key('copy-statement'), onPressed: str(c['statement']).isEmpty ? null : () async {
                await Clipboard.setData(ClipboardData(text: str(c['statement'])));
                if (context.mounted) showAgoraSnack(context, 'Copied');
              }, child: const Text('Copy statement')),
              for (final f in _formats.entries) OutlinedButton(key: Key('credit-${f.key}'),
                onPressed: authors.isEmpty ? null : () => act(context, () async {
                  final out = await api.creditFile(group, subject, f.key);
                  await ipFiles.shareText(str(out['filename']), str(out['content']), mimeType: str(out['media_type']));
                }), child: Text('Share: ${f.value}')),
            ]),
          ]),
          ExpansionTile(title: const Text('Which work earns which role'), children: [
            padded(small(context, 'Roles come from CRediT, the list many journals use. ${boolean(mapping['can_edit'])
              ? 'Your group can change what each kind of work counts for.' : 'Group admins can change this.'}')),
            if (!boolean(mapping['can_edit'])) for (final k in workKinds.entries) padded(Fact(k.value,
              strList(obj(mapping['mapping'])[k.key]).isEmpty ? 'No role' : strList(obj(mapping['mapping'])[k.key]).join(', ')))
            else ...[
              PickTile(label: 'Kind of work', value: _mapKind, options: workKinds, onChanged: (v) => setState(() {
                _mapKind = v;
                _roles = {...strList(obj(mapping['mapping'])[v])};
              })),
              for (final r in strList(mapping['roles'])) CheckboxListTile(title: Text(r), value: roles.contains(r),
                controlAffinity: ListTileControlAffinity.leading,
                onChanged: (v) => setState(() => v == true ? roles.add(r) : roles.remove(r))),
              padded(FilledButton(key: const Key('save-mapping'), onPressed: () async {
                if (await act(context, () => api.setCreditMapping(group, _mapKind, roles.toList()), done: 'Saved') && mounted) {
                  setState(() => _version++);
                }
              }, child: const Text('Save'))),
            ],
          ]),
        ]);
      });
  }
}
