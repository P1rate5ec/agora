import 'package:flutter/services.dart' show FilteringTextInputFormatter;
import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';

/// The most members any group can have (groups/service.py HARD_MAX_MEMBERS).
const mostGroupMembers = 50;

/// How many people the group takes (`PATCH /v1/groups/{id} {max_members}`): from those already in it up to
/// [mostGroupMembers].
class GroupLimitScreen extends StatefulWidget {
  const GroupLimitScreen({super.key, required this.group});

  final AgoraGroup group;

  @override
  State<GroupLimitScreen> createState() => _GroupLimitScreenState();
}

class _GroupLimitScreenState extends State<GroupLimitScreen> {
  late final _limit = TextEditingController(text: '${widget.group.maxMembers ?? ''}');
  bool _busy = false;
  String? _wrong, _problem;

  int get _least => widget.group.memberCount > 2 ? widget.group.memberCount : 2;

  @override
  void dispose() {
    _limit.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final n = int.tryParse(_limit.text.trim());
    final wrong = n == null ? 'Enter a number.'
      : n > mostGroupMembers ? 'A group can have at most $mostGroupMembers members.'
      : n < _least ? (_least == 2 ? 'A group needs room for at least 2 members.'
          : 'There are already $_least members. The limit cannot be lower.') : null;
    setState(() { _wrong = wrong; _problem = null; });
    if (wrong != null) return;
    if (n == widget.group.maxMembers) return Navigator.pop(context);
    setState(() => _busy = true);
    try {
      await AgoraScope.of(context).agora.groupAdmin.update(widget.group.id, maxMembers: n);
      if (!mounted) return;
      showAgoraSnack(context, 'The group now takes up to $n members.');
      Navigator.pop(context);
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        // Someone joined while this was open.
        _problem = '$e'.contains('below the current member count')
          ? 'There are more members now than this limit allows. Choose a higher number.' : friendlyError(e);
      });
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Member limit'), actions: [
      TextButton(key: const Key('limit-save'), onPressed: _busy ? null : _save,
        child: Text(_busy ? 'Saving…' : 'Save'))]),
    body: ListView(padding: const EdgeInsets.all(16), children: [
      TextField(key: const Key('limit-number'), controller: _limit, keyboardType: TextInputType.number,
        inputFormatters: [FilteringTextInputFormatter.digitsOnly], maxLength: 2, onSubmitted: (_) => _save(),
        decoration: InputDecoration(labelText: 'Most members', counterText: '', errorText: _wrong, errorMaxLines: 3,
          helperText: 'From $_least to $mostGroupMembers.')),
      const HelpText('When the group is full, nobody else can join until someone leaves or you raise the limit. '
        'Groups of 5 to 12 people tend to work best.', padding: EdgeInsets.only(top: 12)),
      if (_problem case final p?) Padding(padding: const EdgeInsets.only(top: 12), child: ProblemText(p)),
    ]));
}
