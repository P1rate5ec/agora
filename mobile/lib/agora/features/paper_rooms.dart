import 'package:material_ui/material_ui.dart';

import '../services.dart';
import '../widgets/parts.dart';
import 'feature_forms.dart';
import 'feature_parts.dart';
import 'paper_clubs.dart';
import 'paper_room.dart';
import 'paper_rooms_api.dart';

/// Paper Rooms: one group chat about one paper, and the journal clubs of the member's groups.
class PaperRoomsScreen extends StatefulWidget {
  const PaperRoomsScreen({super.key, this.initialTab = 0});

  final int initialTab;

  @override
  State<PaperRoomsScreen> createState() => _PaperRoomsScreenState();
}

class _PaperRoomsScreenState extends State<PaperRoomsScreen> {
  int _version = 0;

  Future<void> _show(String id) async {
    await openScreen<void>(context, PaperRoomScreen(roomId: id));
    if (mounted) setState(() => _version++);
  }

  Future<void> _open() async {
    final id = await openScreen<String>(context, const OpenRoomScreen());
    if (id != null && mounted) await _show(id);
  }

  @override
  Widget build(BuildContext context) {
    final api = AgoraScope.of(context).features.paperRooms;
    return ToolTabs(title: 'Paper Rooms', initial: widget.initialTab,
      button: FloatingActionButton.extended(onPressed: _open, icon: const Icon(Icons.add), label: const Text('Open a room')),
      tabs: [
        ('My rooms', PagedList<RoomRow>(key: ValueKey('mine$_version'), load: api.mine, idOf: (r) => r.id,
          empty: const EmptyNote(title: 'No rooms yet',
            text: 'A room is a group chat about one paper. Open your first one with a link to the paper.'),
          item: (context, r, _) => Panel(title: r.title, onTap: () => _show(r.id), children: [
            Quiet(byline(r.authors, r.year)),
            Quiet([countOf(r.people, 'person', 'people'), if (r.network) 'open to connections',
              if (r.archived) 'read only'].join(' · ')),
          ]))),
        ('From connections', PagedList<RoomDoor>(key: ValueKey('open$_version'), idOf: (d) => d.id,
          load: (_) async => (await api.open(), false),
          empty: const EmptyNote(title: 'Nothing open right now',
            text: 'When a connection opens a paper room to their network, you can join it here.'),
          item: (context, d, _) => DoorPanel(door: d, onTap: () => _show(d.id)))),
        ('Journal clubs', const ClubsTab()),
      ]);
  }
}

class DoorPanel extends StatelessWidget {
  const DoorPanel({super.key, required this.door, required this.onTap});

  final RoomDoor door;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Panel(title: door.title, onTap: onTap, children: [
    Quiet(byline(door.authors, door.year)),
    Quiet('Opened by ${door.hostName} · ${countOf(door.people, 'person', 'people')}'),
  ]);
}

/// Fields for a paper Agora could not find.
class PaperFields {
  final title = TextEditingController(), authors = TextEditingController(), year = TextEditingController(),
    url = TextEditingController(), abstract = TextEditingController();

  void dispose() {
    for (final c in [title, authors, year, url, abstract]) {
      c.dispose();
    }
  }

  String? problem() {
    final y = year.text.trim(), n = int.tryParse(y), link = url.text.trim();
    if (title.text.trim().length < 3) return "Write the paper's title.";
    if (y.isNotEmpty && (n == null || n < 1000 || n > 2200)) return 'Write the year with four digits.';
    if (link.isNotEmpty && !RegExp(r'^https?://\S+$').hasMatch(link)) return 'The link must start with https://';
    return null;
  }

  Paper get paper => Paper(title: title.text.trim(), authors: commaList(authors.text, max: 50),
    year: int.tryParse(year.text.trim()), url: url.text.trim(), abstract: abstract.text.trim());

  List<Widget> build() => [
    Field(label: 'Title', controller: title, maxLength: 400),
    Field(label: 'Authors', controller: authors, maxLength: 2000, helper: 'Separate names with commas.'),
    Field(label: 'Year', controller: year, maxLength: 4, keyboard: TextInputType.number),
    Field(label: 'Link', controller: url, maxLength: 500, hint: 'https://', keyboard: TextInputType.url),
    Field(label: 'Abstract (optional)', controller: abstract, maxLength: 6000, lines: 4),
  ];
}

/// Find a paper by link, then open a room for it (or go to the one that exists). Papers nobody can look up are typed in.
/// Closes with the id of the room to show.
class OpenRoomScreen extends StatefulWidget {
  const OpenRoomScreen({super.key});

  @override
  State<OpenRoomScreen> createState() => _OpenRoomScreenState();
}

class _OpenRoomScreenState extends State<OpenRoomScreen> {
  final _id = TextEditingController();
  final _typed = PaperFields();
  PaperLookup? _found;
  bool _typing = false;
  bool _network = false;
  bool? _ai; // null: not chosen

  @override
  void dispose() {
    _id.dispose();
    _typed.dispose();
    super.dispose();
  }

  Future<void> _find() => act(context, () async {
    final found = await AgoraScope.of(context).features.paperRooms.lookup(_id.text.trim());
    if (mounted) setState(() { _found = found; _typing = found.paper == null; });
  });

  @override
  Widget build(BuildContext context) {
    final found = _found;
    final paper = found?.paper;
    final ready = _typing || paper != null;
    final api = AgoraScope.of(context).features.paperRooms;
    if (!ready || found?.myRoomId != null) {
      return Scaffold(appBar: AppBar(title: const Text('Open a room')), body: SafeArea(child: ListView(
        padding: const EdgeInsets.all(16), children: [
          const Text('Talk about one paper with a few people. First, which paper?'),
          Field(label: 'Link to the paper, DOI or arXiv number', controller: _id, maxLength: 300,
            hint: 'https://doi.org/…', keyboard: TextInputType.url, onChanged: (_) => setState(() => _found = null)),
          const SizedBox(height: 8),
          BusyButton('Find', busyLabel: 'Looking…', look: ButtonLook.filled,
            onPressed: _id.text.trim().isEmpty ? null : _find),
          if (found?.myRoomId case final String room) ...[
            const SizedBox(height: 16),
            Semantics(liveRegion: true, child: const Text('You already have a room for this paper.')),
            OutlinedButton(onPressed: () => Navigator.pop(context, room), child: const Text('Go to the room')),
          ] else TextButton(onPressed: () => setState(() { _id.clear(); _typing = true; }),
            child: const Text('The paper has no link')),
        ])));
    }
    final identifier = _id.text.trim();
    return FormPage(title: 'Open a room', action: 'Open a room', busy: 'Opening…',
      check: () => paper == null ? _typed.problem() : null,
      dirty: () => _typed.title.text.trim().isNotEmpty,
      run: () async => (await api.create(identifier: identifier.isEmpty ? null : identifier,
        details: paper == null ? _typed.paper : null, network: _network, aiSummary: _ai ?? paper != null)).id,
      children: [
        if (found != null && found.openRooms.isNotEmpty) ...[
          const Text('People you know are already talking about it:'),
          for (final d in found.openRooms) DoorPanel(door: d, onTap: () => Navigator.pop(context, d.id)),
          const Quiet('Or open your own room below.'),
        ],
        if (paper != null) Panel(title: paper.title, children: [Quiet(byline(paper.authors, paper.year))])
        else ...[
          if (found != null) const Text('We could not find this paper. You can type in what you know about it.'),
          ..._typed.build(),
        ],
        TextButton(onPressed: () => setState(() { _found = null; _typing = false; }), child: const Text('Another paper')),
        const SectionTitle('Who can join'),
        RoomAudience(network: _network, onChanged: (v) => setState(() => _network = v)),
        SwitchListTile(contentPadding: EdgeInsets.zero, value: _ai ?? paper != null, title: const Text('AI summary'),
          // Text somebody typed in may be unpublished: it goes to a model only when asked for.
          subtitle: Text(paper == null ? 'Off, because what you type in may not be public. Switch it on to have the abstract '
            'sent to an AI model.' : 'Written from the abstract and always labelled as AI. Anyone can hide it.'),
          onChanged: (v) => setState(() => _ai = v)),
      ]);
  }
}
