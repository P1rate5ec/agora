import 'package:material_ui/material_ui.dart';

import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';

/// Whether help and work inside the group count towards members' reputation
/// (`GET`/`POST /v1/reputation/groups/{id}/recognition`; on unless an admin switches it off).
class GroupRecognitionScreen extends StatefulWidget {
  const GroupRecognitionScreen({super.key, required this.groupId});

  final String groupId;

  @override
  State<GroupRecognitionScreen> createState() => _GroupRecognitionScreenState();
}

class _GroupRecognitionScreenState extends State<GroupRecognitionScreen> {
  bool? _changed;
  bool _busy = false;

  Future<void> _set(bool on) async {
    setState(() => _busy = true);
    try {
      final now = await AgoraScope.of(context).agora.reputation.setGroupRecognition(widget.groupId, on);
      if (!mounted) return;
      setState(() => _changed = now);
      showAgoraSnack(context, now ? 'Reputation counts in this group.' : 'Reputation is off in this group.');
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: 'save');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Reputation in this group')),
    body: AgoraLoader<bool>(
      load: () => AgoraScope.of(context).agora.reputation.groupRecognition(widget.groupId),
      builder: (context, loaded, _) => ListView(children: [
        SwitchListTile(key: const Key('group-recognition'), value: _changed ?? loaded, onChanged: _busy ? null : _set,
          title: const Text('Count reputation in this group'),
          subtitle: const Text("When on, confirmed help and awards given here add to members' reputation. When off, "
            'nothing in this group earns points. Points already earned stay.')),
      ])));
}
