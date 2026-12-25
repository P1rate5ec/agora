import 'package:material_ui/material_ui.dart';

import '../features/launch_features.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'ai_client.dart';
import 'ai_common.dart';
import 'room_screen.dart';

/// AI study rooms: several people's assistants work on one question. Each owner is asked, per room, before theirs
/// joins.
class RoomsScreen extends StatelessWidget {
  const RoomsScreen({super.key});

  @override
  Widget build(BuildContext context) => const AiGate(feature: Feature.agents, title: 'AI study rooms',
    child: _Rooms());
}

class _Rooms extends StatefulWidget {
  const _Rooms();

  @override
  State<_Rooms> createState() => _RoomsState();
}

class _RoomsState extends State<_Rooms> with AiBusy {
  Future<void> _openRoom(String id, Future<void> Function() reload) async {
    await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => RoomScreen(roomId: id)));
    await reload();
  }

  @override
  Widget build(BuildContext context) {
    final ai = aiOf(context);
    return Scaffold(
      appBar: AppBar(title: const Text('AI study rooms')),
      body: AgoraLoader<(List<RoomInvite>, List<Room>)>(
        load: () async => (await ai.roomInvites(), await ai.rooms()),
        builder: (context, d, reload) {
          final (invites, rooms) = d;
          Future<void> answer(RoomInvite i, String a) async {
            await act(() => ai.answerRoom(i.roomId, a),
              done: a == 'accept' ? 'Your assistant joined the room.' : 'Declined.');
            await reload();
          }
          return AiPage(children: [
            if (invites.isNotEmpty) const SectionTitle('Invitations'),
            for (final i in invites) Card(margin: const EdgeInsets.fromLTRB(12, 4, 12, 4), child: Padding(
              padding: const EdgeInsets.symmetric(vertical: 8),
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Para('${i.name}, from ${i.invitedBy}', style: Theme.of(context).textTheme.titleSmall),
                Para(i.question),
                HelpText('If you accept, ${i.agentName} takes part (up to ${i.maxRounds} rounds). The room will see: '
                  '${i.shares.isEmpty ? 'nothing from your profile' : fieldWords(i.shares)}, and what it writes.'),
                Buttons([
                  FilledButton(key: Key('room-accept-${i.roomId}'), onPressed: busy ? null : () => answer(i, 'accept'),
                    child: const Text('Accept')),
                  OutlinedButton(key: Key('room-decline-${i.roomId}'),
                    onPressed: busy ? null : () => answer(i, 'decline'), child: const Text('Decline')),
                ]),
              ]))),
            problemLine,
            const SectionTitle('Your rooms'),
            if (rooms.isEmpty) const HelpText('No rooms yet.'),
            for (final r in rooms) ListTile(title: Text(r.name), subtitle: Text(r.stateWords),
              trailing: const Icon(Icons.chevron_right), onTap: () => _openRoom(r.id, reload)),
            _NewRoom(onCreated: (id) => _openRoom(id, reload)),
          ]);
        }));
  }
}

class _NewRoom extends StatefulWidget {
  const _NewRoom({required this.onCreated});

  final Future<void> Function(String id) onCreated;

  @override
  State<_NewRoom> createState() => _NewRoomState();
}

class _NewRoomState extends State<_NewRoom> with AiBusy {
  final _name = TextEditingController();
  final _question = TextEditingController();
  List<Named> _people = const [];
  bool _mine = true;
  int _rounds = 3;
  bool _open = false;

  @override
  void dispose() {
    _name.dispose();
    _question.dispose();
    super.dispose();
  }

  Future<void> _create() async {
    Room? room;
    final ok = await act(() async => room = await aiOf(context).createRoom(name: _name.text.trim(),
      question: _question.text.trim(), userIds: [for (final p in _people) p.id], includeMine: _mine,
      maxRounds: _rounds));
    if (!ok || !mounted) return;
    _name.clear();
    _question.clear();
    setState(() { _people = const []; _open = false; });
    await widget.onCreated(room!.id);
  }

  @override
  Widget build(BuildContext context) {
    if (!_open) {
      return Buttons([FilledButton(key: const Key('new-room'), onPressed: () => setState(() => _open = true),
        child: const Text('Start a room'))]);
    }
    final enough = _people.length + (_mine ? 1 : 0) >= 2;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const SectionTitle('Start a room'),
      const Para('Pick people by name. Their assistants join only if they accept.'),
      Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: TextField(key: const Key('room-name'),
        controller: _name, maxLength: 200, decoration: const InputDecoration(labelText: 'Room name'),
        onChanged: (_) => setState(() {}))),
      Padding(padding: const EdgeInsets.symmetric(horizontal: 16), child: TextField(key: const Key('room-question'),
        controller: _question, minLines: 2, maxLines: 6, maxLength: 4000,
        decoration: const InputDecoration(labelText: 'Question to work on'), onChanged: (_) => setState(() {}))),
      PeoplePicker(label: 'Whose assistants?', search: aiOf(context).roomPeople, picked: _people,
        onChanged: (v) => setState(() => _people = v)),
      CheckboxListTile(value: _mine, title: const Text('Include my own assistant'),
        onChanged: (v) => setState(() => _mine = v == true)),
      ChoiceRow(label: 'Rounds at most', value: '$_rounds',
        options: [for (var i = 1; i <= 5; i++) ('$i', '$i')],
        onChanged: (v) => setState(() => _rounds = int.parse(v))),
      if (!enough) const HelpText('A room needs at least two assistants.'),
      problemLine,
      Buttons([
        FilledButton(key: const Key('create-room'),
          onPressed: busy || !enough || _name.text.trim().isEmpty || _question.text.trim().isEmpty ? null : _create,
          child: Text(busy ? 'Creating…' : 'Create room')),
        TextButton(onPressed: () => setState(() => _open = false), child: const Text('Cancel')),
      ]),
    ]);
  }
}
