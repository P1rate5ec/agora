import 'package:material_ui/material_ui.dart';

import '../../api/agora_models.dart';
import '../../api/json_http.dart';
import '../../services.dart';
import '../private/common.dart';
import 'client.dart';
import 'words.dart';

const _required = {
  'system': 'Say what you studied.', 'method': 'Say how you measured it.', 'quantity': 'Say what you measured.',
  'direction': 'Pick the choice that fits best.', 'expected': 'Say what you expected.', 'observed': 'Say what you saw.',
};

/// Logs a result, or changes [entry]. An entry whose words were kept on a device can only be renamed here: the codes
/// for its words are made on the website.
class AnomalyFormScreen extends StatelessWidget {
  const AnomalyFormScreen({super.key, this.entry});

  final AnomalyEntry? entry;

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).agora;
    final title = entry == null ? 'Log a result' : 'Change this result';
    return LoadedPage<(AnomalyOptions, List<AgoraGroup>)>(
      module: 'anomaly', title: title,
      load: () async {
        final options = await AnomalyClient(api.http).options();
        var groups = <AgoraGroup>[];
        try {
          groups = await api.myGroups();
        } catch (_) {
          // Logging for oneself does not need the list.
        }
        return (options, groups);
      },
      builder: (context, data, _) => [_Form(key: const ValueKey('form'), entry: entry, options: data.$1, groups: data.$2)]);
  }
}

class _Form extends StatefulWidget {
  const _Form({super.key, required this.entry, required this.options, required this.groups});

  final AnomalyEntry? entry;
  final AnomalyOptions options;
  final List<AgoraGroup> groups;

  @override
  State<_Form> createState() => _FormState();
}

class _FormState extends State<_Form> with Busy {
  late final _text = {
    for (final k in [...anomalyFacts, 'label', 'free_text']) if (k != 'direction') k: TextEditingController(
      text: k == 'label' ? widget.entry?.label : k == 'free_text' ? widget.entry?.freeText : widget.entry?.facts[k]),
  };
  late String _direction = widget.entry?.facts['direction'] ?? '';
  late String _group = widget.entry?.groupId ?? '';
  late bool _seek = widget.entry?.seekMatch ?? true;
  late bool _meaning = widget.entry?.compareMeaning ?? false;
  bool _tried = false, _changed = false, _saved = false;

  bool get _codesOnly => widget.entry?.wordsOnDevice ?? false;

  @override
  void dispose() {
    for (final c in _text.values) {
      c.dispose();
    }
    super.dispose();
  }

  String _value(String k) => k == 'direction' ? _direction : _text[k]!.text.trim();

  String? _missing(String k) => !_codesOnly && _required.containsKey(k) && _value(k).isEmpty ? _required[k] : null;

  void _touch([VoidCallback? change]) => setState(() { change?.call(); _changed = true; });

  Future<void> _save() async {
    setState(() { _tried = true; problem = null; });
    if (_required.keys.any((k) => _missing(k) != null)) {
      return setState(() => problem = 'Some answers are still missing. They are marked above.');
    }
    final body = <String, Object?>{
      'label': _value('label'), 'seek_match': _seek,
      if (!_codesOnly) ...{
        for (final k in anomalyFacts) k: _value(k),
        'free_text': _value('free_text'), 'group_id': _group.isEmpty ? null : _group,
        'compare_meaning': widget.options.meaning && _meaning,
      },
    };
    final drawer = AnomalyClient(AgoraScope.of(context).agora.http);
    final entry = widget.entry;
    final done = await run(() async {
      if (entry == null) {
        await drawer.create({...body, 'mode': 'server'});
      } else {
        await drawer.update(entry.id, body);
      }
    }, words: (e) => e is AgoraApiException && e.statusCode >= 500 ? 'That was not saved. Please try again.'
      : serverWords(e));
    if (!done || !mounted) return;
    _saved = true;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(entry == null ? 'It is in your drawer.' : 'Changes saved.')));
    Navigator.of(context).pop();
  }

  Widget _field(String k, {String? label, String? help, String? example, int lines = 1, int max = 300}) {
    final bad = _tried ? _missing(k) : null;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      PrivateField(controller: _text[k]!, label: label ?? factLabels[k]!, lines: lines, max: max,
        help: [if (example != null) 'For example: $example.', ?help].join(' ').nullIfEmpty,
        onChanged: (_) => _touch()),
      if (bad != null) Padding(padding: const EdgeInsets.only(bottom: 12), child: Semantics(liveRegion: true,
        child: Text(bad, style: TextStyle(color: Theme.of(context).colorScheme.error)))),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    final o = widget.options;
    final directionBad = _tried ? _missing('direction') : null;
    return KeepTyped(typed: () => _changed && !_saved, child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (_codesOnly) const Section(children: [Para('The words of this entry are not on Agora. Here you can rename it or switch comparing. To change what it says, use the website and the copy you saved.')])
      else ...[
        if (widget.entry == null) const Para('Something you measured or saw that should not have happened. Only you can see it unless you share it with a group.'),
        Section(title: '1. What you were looking at', children: [
          _field('system', example: 'Zebrafish embryos, 2 days old',
            help: 'The species, material, machine or program. Be exact: this has to fit for a match.'),
          _field('quantity', example: 'Heart rate', help: 'One thing only. Log a second surprise as its own entry.'),
          _field('method', example: 'Counting beats in microscope videos'),
          _field('other_names', label: 'Other names for it (optional)', example: 'Danio rerio; heartbeat, pulse',
            help: 'Abbreviations and other words people use.'),
        ]),
        Section(title: '2. What was odd', children: [
          Text(factLabels['direction']!),
          RadioGroup<String>(groupValue: _direction, onChanged: (v) => _touch(() => _direction = v ?? _direction),
            child: Column(children: [
              for (final d in o.directions) RadioListTile<String>(contentPadding: EdgeInsets.zero, value: d,
                title: Text(directionText(d))),
            ])),
          if (directionBad != null) Text(directionBad, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          _field('expected', lines: 2, max: 2000, example: 'The heart slows down in cold water'),
          _field('observed', lines: 3, max: 2000, example: 'The heart sped up within a minute and stayed fast',
            help: 'One or two plain sentences. No names of people or projects.'),
          _field('magnitude', label: 'How big the surprise was (optional)', max: 200, example: '30% or 2 times or 15 mmHg'),
          _field('conditions', label: 'The conditions (optional)', lines: 2, max: 2000,
            example: 'Water at 18 °C, in the dark, no drug',
            help: 'Temperature, dose, time, settings: anything someone would need to see the same thing.'),
        ]),
      ],
      Section(title: '3. For you', children: [
        _field('label', label: 'Name of this entry (optional)', max: 120, example: 'Cold water puzzle',
          help: _codesOnly ? 'Agora can read this name. Do not put the finding in it.'
            : 'Only shown to you, and to your group if you share it.'),
        if (!_codesOnly) _field('free_text', label: 'Private notes (optional)', lines: 3, max: 10000,
          help: 'Never compared with anyone’s.'),
        if (!_codesOnly && widget.groups.isNotEmpty) ...[
          const Text('Share with a group (optional)'),
          RadioGroup<String>(groupValue: _group, onChanged: (v) => _touch(() => _group = v ?? ''),
            child: Column(children: [
              const RadioListTile<String>(contentPadding: EdgeInsets.zero, value: '', title: Text('Nobody, only me')),
              for (final g in widget.groups) RadioListTile<String>(contentPadding: EdgeInsets.zero, value: g.id,
                title: Text(g.name)),
            ])),
          const Hint('Everyone in that group can read the whole entry.'),
        ],
      ]),
      Section(title: '4. Finding someone who saw the same', children: [
        SwitchListTile(contentPadding: EdgeInsets.zero, value: _seek, onChanged: (v) => _touch(() => _seek = v),
          title: const Text('Compare with other people’s results'),
          subtitle: Text('Starts ${o.waitFrom} to ${o.waitTo} days after you save. If someone fits, you are both told only that a similar result exists, and each asked whether to be introduced.')),
        if (o.meaning && !_codesOnly) SwitchListTile(contentPadding: EdgeInsets.zero, value: _meaning,
          onChanged: _seek ? (v) => _touch(() => _meaning = v) : null,
          title: const Text('Also compare the meaning of my sentences'),
          subtitle: const Text('A language model on Agora’s own servers reads what you saw, measured and expected. Nothing is sent to another company or used for training.')),
        if (widget.entry == null) const Hint('To keep your words off Agora’s servers, log the result on the website, where only codes for the words are sent.'),
      ]),
      Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: FilledButton(onPressed: busy ? null : _save,
        child: Text(busy ? 'Saving…' : widget.entry == null ? 'Put it in the drawer' : 'Save changes'))),
      Problem(problem),
      if (widget.entry != null) const Hint('New facts start the waiting time again, and end any match this entry had.'),
    ]));
  }
}

extension on String {
  String? get nullIfEmpty => isEmpty ? null : this;
}
