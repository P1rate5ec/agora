import 'package:material_ui/material_ui.dart';

import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'feature_forms.dart';
import 'feature_parts.dart';
import 'second_opinion_api.dart';

/// Whether this member is asked as an expert, and on what terms.
class ExpertProfileTab extends StatelessWidget {
  const ExpertProfileTab({super.key});

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).features.secondOpinion;
    return AgoraLoader<(ExpertProfile?,)>(load: () async => (await api.expert(),), builder: (context, data, reload) {
      final expert = data.$1;
      Future<void> edit() async {
        if (await openScreen<Object?>(context, ExpertFormScreen(expert: expert)) == true && context.mounted) {
          showAgoraSnack(context, 'Saved.');
          await reload();
        }
      }
      if (expert == null) {
        return ListView(children: [EmptyNote(title: 'Answer as an expert',
          text: 'Opt in to be asked questions in your fields. Answering is free for both sides, and you can pause or '
            'leave at any time.', action: FilledButton(onPressed: edit, child: const Text('Set up')))]);
      }
      final rate = expert.acceptanceRate;
      return ListView(physics: const AlwaysScrollableScrollPhysics(), padding: const EdgeInsets.only(top: 6, bottom: 96), children: [
        Panel(title: expert.verified ? 'Verified by your papers' : 'Not verified yet', children: [
          if (!expert.verified) const Text('You are asked as an expert only once a paper you imported is verified as '
            'yours and matches one of your fields. Connect ORCID and import your work on your profile, then save here '
            'again.')
          else for (final e in expert.papers.entries) Text('${e.key}: ${e.value == 0 ? 'no verified paper yet'
            : countOf(e.value, 'verified paper', 'verified papers')}'),
          Quiet(['${expert.takenThisWeek} of ${expert.weeklyCap} taken this week', '${expert.answers} answered',
            if (rate != null) '${(rate * 100).round()}% accepted'].join(' · ')),
        ]),
        Panel(title: 'Your settings', children: [
          Facts([('Fields', expert.fields.join(', ')), ('Taking questions', expert.available ? 'Yes' : 'Paused'),
            ('Confidential questions', expert.confidential ? 'Yes' : 'No'), ('At most', '${expert.weeklyCap} a week'),
            ('Institution', expert.institution), ('Note', expert.note)]),
          Buttons([
            OutlinedButton(onPressed: edit, child: const Text('Change')),
            TextButton(child: const Text('Stop being an expert'), onPressed: () async {
              if (await confirmAndRun(context, title: 'Remove your expert profile?', action: 'Remove it', danger: true,
                  body: 'You are no longer asked as an expert. Teammates can still ask you.', run: api.leaveExperts)) {
                await reload();
              }
            }),
          ]),
        ]),
      ]);
    });
  }
}

class ExpertFormScreen extends StatefulWidget {
  const ExpertFormScreen({super.key, this.expert});

  final ExpertProfile? expert;

  @override
  State<ExpertFormScreen> createState() => _ExpertFormScreenState();
}

class _ExpertFormScreenState extends State<ExpertFormScreen> {
  late final _fields = TextEditingController(text: widget.expert?.fields.join(', '));
  late final _institution = TextEditingController(text: widget.expert?.institution);
  late final _note = TextEditingController(text: widget.expert?.note);
  late bool _available = widget.expert?.available ?? true;
  late bool _confidential = widget.expert?.confidential ?? true;
  late int _cap = widget.expert?.weeklyCap ?? 3;

  @override
  void dispose() {
    for (final c in [_fields, _institution, _note]) {
      c.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormPage(title: 'Expert profile', busy: 'Saving…',
    action: widget.expert == null ? 'Opt in' : 'Save',
    check: () {
      final n = commaList(_fields.text, max: 99).length;
      return n < 1 || n > 10 ? 'Name between 1 and 10 fields, separated by commas.' : null;
    },
    run: () async {
      await AgoraScope.of(context).features.secondOpinion.saveExpert(fields: commaList(_fields.text),
        available: _available, note: _note.text.trim(), institution: _institution.text.trim(),
        confidential: _confidential, weeklyCap: _cap);
      return true;
    },
    children: [
      Field(label: 'Your fields', controller: _fields, maxLength: 1000,
        helper: 'Separated by commas, for example: CRISPR screens, protein imaging'),
      SwitchListTile(contentPadding: EdgeInsets.zero, value: _available, title: const Text('Taking questions'),
        subtitle: const Text('Turn off to pause. Your profile is kept.'),
        onChanged: (v) => setState(() => _available = v)),
      SwitchListTile(contentPadding: EdgeInsets.zero, value: _confidential,
        title: const Text('Confidential questions too'),
        subtitle: const Text('You agree to keep each one private before you read it.'),
        onChanged: (v) => setState(() => _confidential = v)),
      Choice<int>(label: 'At most', value: _cap,
        options: {for (final n in {1, 2, 3, 5, 10, 20, _cap}.toList()..sort()) n: '$n a week'},
        onChanged: (v) => setState(() => _cap = v)),
      Field(label: 'Your institution', controller: _institution, maxLength: 300,
        helper: 'Used to avoid conflicts of interest.'),
      Field(label: 'Availability note (optional)', controller: _note, maxLength: 300),
    ]);
}
