import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/parts.dart';
import 'kit.dart';

typedef Picked = ({String id, String name});

/// Finds one member by name. Null when nobody was chosen.
Future<Picked?> pickMember(BuildContext context, {required String title, String help = '',
    Set<String> exclude = const {}}) =>
  showModalBottomSheet<Picked>(context: context, isScrollControlled: true, useSafeArea: true, showDragHandle: true,
    builder: (_) => _Picker(title: title, help: help, exclude: exclude));

class _Picker extends StatefulWidget {
  const _Picker({required this.title, required this.help, required this.exclude});

  final String title, help;
  final Set<String> exclude;

  @override
  State<_Picker> createState() => _PickerState();
}

class _PickerState extends State<_Picker> {
  Timer? _wait;
  List<Picked>? _found;
  Object? _error;
  bool _busy = false;
  int _seq = 0;

  @override
  void dispose() {
    _wait?.cancel();
    super.dispose();
  }

  void _typed(String text) {
    _wait?.cancel();
    final q = text.trim();
    final seq = ++_seq;
    if (q.length < 2) {
      setState(() { _found = null; _error = null; _busy = false; });
      return;
    }
    setState(() => _busy = true);
    _wait = Timer(const Duration(milliseconds: 350), () async {
      final care = AgoraScope.of(context).agora.care;
      try {
        final hits = await care.search(q, type: 'people');
        if (mounted && seq == _seq) {
          setState(() {
            _error = null;
            _found = [for (final h in hits) if (!widget.exclude.contains(h.id)) (id: h.id, name: h.title)];
          });
        }
      } catch (e) {
        if (mounted && seq == _seq) setState(() { _found = null; _error = e; });
      } finally {
        if (mounted && seq == _seq) setState(() => _busy = false);
      }
    });
  }

  @override
  Widget build(BuildContext context) => Padding(
    padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(context).bottom),
    child: ListView(shrinkWrap: true, padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
      Semantics(header: true, child: Text(widget.title, style: Theme.of(context).textTheme.titleMedium)),
      if (widget.help.isNotEmpty) Quiet(widget.help, top: 4),
      const SizedBox(height: 12),
      TextField(autofocus: true, onChanged: _typed, decoration: const InputDecoration(labelText: 'Name of the member')),
      if (_busy) const Padding(padding: EdgeInsets.only(top: 12),
        child: LinearProgressIndicator(semanticsLabel: 'Searching')),
      if (_error != null) ProblemText(friendlyError(_error!)),
      if (_found != null && _found!.isEmpty && !_busy) const Quiet('Nobody found with that name.', top: 12),
      for (final p in _found ?? const <Picked>[]) ListTile(contentPadding: EdgeInsets.zero, title: Text(p.name),
        onTap: () => Navigator.pop(context, p)),
    ]));
}
