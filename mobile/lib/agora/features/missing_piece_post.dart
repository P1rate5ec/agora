import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../services.dart';
import '../widgets/parts.dart';
import 'feature_forms.dart';
import 'feature_parts.dart';
import 'missing_piece_request.dart' show pieceOffers;

/// Post a missing piece. Asking the right few people is the default; the open board is a choice.
class PostPieceScreen extends StatefulWidget {
  const PostPieceScreen({super.key});

  @override
  State<PostPieceScreen> createState() => _PostPieceScreenState();
}

class _PostPieceScreenState extends State<PostPieceScreen> {
  final _title = TextEditingController(), _description = TextEditingController(), _skills = TextEditingController(),
    _field = TextEditingController();
  final _offers = <String>{};
  bool _board = false;
  bool _paid = false;
  String _group = '';
  List<AgoraGroup> _groups = const [];
  bool _asked = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_asked) return;
    _asked = true;
    // Both only add choices: the form works without them.
    final s = AgoraScope.of(context);
    unawaited(s.agora.myGroups().then((g) { if (mounted) setState(() => _groups = g); }, onError: (_) {}));
    unawaited(s.features.missingPiece.settings().then((p) { if (mounted) setState(() => _paid = p.paid); },
      onError: (_) {}));
  }

  @override
  void dispose() {
    for (final c in [_title, _description, _skills, _field]) {
      c.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormPage(title: 'Post a missing piece', action: 'Post and find people',
    busy: 'Finding people…',
    check: () => _title.text.trim().isEmpty ? 'Say in one line what is missing.'
      : _description.text.trim().isEmpty && commaList(_skills.text).isEmpty
        ? 'Add a few details or at least one skill, so we can find the right people.' : null,
    dirty: () => [_title, _description].any((c) => c.text.trim().isNotEmpty),
    run: () => AgoraScope.of(context).features.missingPiece.post(title: _title.text.trim(),
      description: _description.text.trim(), skills: commaList(_skills.text), field: _field.text.trim(),
      offers: _offers.toList(), board: _board, groupId: _group.isEmpty ? null : _group),
    children: [
      Field(label: 'What is missing?', controller: _title, maxLength: 300,
        hint: 'Our model diverges when the time step changes', helper: 'One line, one problem.'),
      Field(label: 'Details', controller: _description, maxLength: 5000, lines: 5,
        hint: 'What you tried, where it stops, what a good answer looks like',
        helper: 'Leave out anything you cannot share yet. The people we ask will read this.'),
      Field(label: 'Skills that would help', controller: _skills, maxLength: 1000, hint: 'Julia, stochastic PDEs',
        helper: 'Separate them with commas.'),
      Field(label: 'Field (optional)', controller: _field, maxLength: 200, hint: 'Ecology'),
      if (_groups.isNotEmpty) Choice<String>(label: 'For a group (optional)', value: _group,
        options: {'': 'Just me', for (final g in _groups) g.id: g.name}, onChanged: (v) => setState(() => _group = v)),
      const SectionTitle('Who can see it?'),
      RadioGroup<bool>(groupValue: _board, onChanged: (v) => setState(() => _board = v ?? false), child: const Column(children: [
        RadioListTile<bool>(value: false, contentPadding: EdgeInsets.zero, title: Text('Only the people we ask'),
          subtitle: Text('We ask up to five people whose work fits. Nobody else sees your name or the problem. After '
            'three days without an offer we ask a few more.')),
        RadioListTile<bool>(value: true, contentPadding: EdgeInsets.zero, title: Text('Those people and the open board'),
          subtitle: Text('Every member can read it and offer to help.')),
      ])),
      const SectionTitle('What you offer (optional)'),
      for (final o in pieceOffers.entries) if (o.key != 'paid' || _paid) CheckboxListTile(
        contentPadding: EdgeInsets.zero, controlAffinity: ListTileControlAffinity.leading,
        title: Text(o.value), value: _offers.contains(o.key),
        onChanged: (v) => setState(() => v == true ? _offers.add(o.key) : _offers.remove(o.key))),
      const Quiet('An offer is a promise between you two, not a contract.'),
    ]);
}
