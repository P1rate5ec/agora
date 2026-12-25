import 'package:material_ui/material_ui.dart';

import '../api/json_http.dart' show AgoraApiException;
import '../api/papers.dart';
import '../features/feature_parts.dart';
import '../services.dart';
import '../widgets/errors.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';

/// Settings > Papers: bring in the member's own papers, which matching works from, and see what is there. The same
/// two ways and the same words as the web's papers section.
class PapersScreen extends StatefulWidget {
  const PapersScreen({super.key});

  @override
  State<PapersScreen> createState() => _PapersScreenState();
}

class _PapersScreenState extends State<PapersScreen> {
  int _version = 0;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Papers')),
    body: SafeArea(child: ListView(padding: const EdgeInsets.only(top: 6, bottom: 32), children: [
      PapersImport(onChanged: () => setState(() => _version++)),
      const SectionTitle('Your papers here'),
      _MyPapers(key: ValueKey(_version)),
    ])));
}

/// The two ways in, also a page of onboarding.
class PapersImport extends StatelessWidget {
  const PapersImport({super.key, this.onChanged});

  final VoidCallback? onChanged;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
    _VerifiedPapers(onChanged: onChanged),
    _UnverifiedPapers(onChanged: onChanged),
  ]);
}

class _MyPapers extends StatelessWidget {
  const _MyPapers({super.key});

  @override
  Widget build(BuildContext context) => FutureBuilder<List<Paper>>(
    future: AgoraScope.of(context).agora.papers.mine(),
    builder: (context, snap) {
      if (snap.hasError) return HelpText("Couldn't load your papers. ${friendlyError(snap.error!)}");
      final papers = snap.data;
      if (papers == null) {
        return const Padding(padding: EdgeInsets.all(16),
          child: Center(child: CircularProgressIndicator(semanticsLabel: 'Loading your papers')));
      }
      if (papers.isEmpty) return const HelpText('None yet. Papers give matching the most to work with.');
      return Column(children: [for (final p in papers) ListTile(title: Text(p.title),
        subtitle: Text([if (p.year != null) '${p.year}', if (p.verified) 'verified' else 'unverified'].join(' · ')))]);
    });
}

/// Papers of the ORCID iD the member signed in with. Without such a sign-in it only says so.
class _VerifiedPapers extends StatefulWidget {
  const _VerifiedPapers({this.onChanged});

  final VoidCallback? onChanged;

  @override
  State<_VerifiedPapers> createState() => _VerifiedPapersState();
}

class _VerifiedPapersState extends State<_VerifiedPapers> {
  Future<String?>? _orcid;
  bool _openAlex = true;
  VerifiedImport? _done;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _orcid ??= AgoraScope.of(context).agora.papers.verifiedOrcid();
  }

  Future<void> _import() => act(context, () async {
    final done = await AgoraScope.of(context).agora.papers.importVerified(openAlex: _openAlex);
    if (mounted) setState(() => _done = done);
    widget.onChanged?.call();
  }, doing: 'import your papers');

  @override
  Widget build(BuildContext context) => FutureBuilder<String?>(future: _orcid, builder: (context, snap) {
    if (snap.connectionState != ConnectionState.done || snap.hasError) return const SizedBox.shrink();
    final done = _done;
    return Panel(title: 'Verified papers from ORCID', children: [
      const Quiet('Nothing is imported without your consent. We store titles, abstracts, DOIs and topics to improve '
        'matching.'),
      if (snap.data == null) const Text('Verified import needs an ORCID sign-in. You can skip this.')
      else ...[
        Text('You signed in with ORCID (${snap.data}). Import the works linked to that iD; they are marked as verified.'),
        CheckboxListTile(contentPadding: EdgeInsets.zero, controlAffinity: ListTileControlAffinity.leading,
          title: const Text('Also look up topics in OpenAlex'), value: _openAlex,
          onChanged: (v) => setState(() => _openAlex = v ?? false)),
        Buttons([BusyButton('Import verified works', key: const Key('import-verified'), busyLabel: 'Importing…',
          onPressed: _import)]),
      ],
      if (done != null) Semantics(liveRegion: true, child: Padding(padding: const EdgeInsets.only(top: 8),
        child: Text([
          'Works imported: ${done.count}.',
          if (done.failed.isNotEmpty) 'Some sources did not answer: ${done.failed.join(', ')}. Try again later.',
        ].join(' ')))),
    ]);
  });
}

const _shared = 'A name search sends only the name you type to OpenAlex, a public research database. Nobody has checked '
  'that this is you, so everything imported this way is labelled unverified. Unverified works shape who Agora suggests '
  'to you and to whom you are suggested, but they are never used to tell other members that you share co-authors, '
  'topics or fields. Works come from OpenAlex only; ORCID is not contacted. You can remove it at any time and the '
  'imported works are deleted.';

/// Papers of an ORCID iD the member types or an author page they pick: labelled unverified everywhere.
class _UnverifiedPapers extends StatefulWidget {
  const _UnverifiedPapers({this.onChanged});

  final VoidCallback? onChanged;

  @override
  State<_UnverifiedPapers> createState() => _UnverifiedPapersState();
}

class _UnverifiedPapersState extends State<_UnverifiedPapers> {
  final _name = TextEditingController(), _orcid = TextEditingController();
  bool _byName = true, _started = false, _loading = true, _busy = false;
  LinkedIdentity? _linked;
  Object? _loadError;
  List<AuthorPage>? _found;
  String? _problem, _done;

  PapersClient get _api => AgoraScope.of(context).agora.papers;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_started) return;
    _started = true;
    _load();
  }

  @override
  void dispose() {
    _name.dispose();
    _orcid.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    if (_loadError != null) setState(() { _loadError = null; _loading = true; });
    try {
      final linked = await _api.identity();
      if (mounted) setState(() { _linked = linked; _loading = false; });
    } catch (e) {
      if (mounted) setState(() { _loadError = e; _loading = false; });
    }
  }

  Future<void> _run(Future<void> Function() call) async {
    if (_busy) return;
    FocusScope.of(context).unfocus();
    setState(() { _busy = true; _problem = _done = null; });
    try {
      await call();
    } catch (e) {
      if (mounted) {
        setState(() => _problem = switch (e is AgoraApiException ? e.statusCode : 0) {
          429 => 'Too many searches. Wait a minute and try again.',
          409 => 'You can link one unverified identity at a time. Remove the current one first.',
          _ => friendlyError(e)});
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _search() => _run(() async {
    if (_name.text.trim().length < 2) {
      setState(() => _problem = 'Type your name first.');
      return;
    }
    setState(() => _found = null);
    final found = await _api.searchAuthors(_name.text.trim());
    if (mounted) setState(() => _found = found);
  });

  Future<void> _import(String identity, String name) => _run(() async {
    final n = await _api.claim(identity, name: name);
    if (!mounted) return;
    setState(() { _found = null; _done = 'Imported ${countOf(n, 'work', 'works')}. They are shown as unverified.'; });
    widget.onChanged?.call();
    await _load();
  });

  Future<void> _importOrcid() async {
    final id = normaliseOrcid(_orcid.text) ?? normaliseAuthorId(_orcid.text);
    if (id != null) return _import(id, '');
    setState(() => _problem = 'That is not a valid ORCID iD. Check the digits and the last character.');
  }

  Future<void> _remove() async {
    final removed = await confirmAndRun(context, title: 'Delete the imported works?',
      body: 'The works are deleted and this identity is unlinked.', action: 'Yes, delete', danger: true,
      run: _api.removeIdentity);
    if (!removed || !mounted) return;
    setState(() { _linked = null; _done = 'Removed. The imported works were deleted.'; });
    widget.onChanged?.call();
  }

  List<Widget> _link(LinkedIdentity linked) => [
    const Tags([Tag('unverified')]),
    Text([if (linked.name.isNotEmpty) linked.name, linked.accountId].join(' · ')),
    const Quiet('Agora has not checked that this identity is yours, and it does not become verified later. If the owner '
      'of this ORCID iD signs in to Agora with it, this link and its imported works are removed.'),
    Buttons([OutlinedButton(key: const Key('papers-remove'), onPressed: _busy ? null : _remove,
      child: const Text('Remove and delete imported works'))]),
  ];

  List<Widget> _ways() => [
    const SizedBox(height: 8),
    // Under each other when large text leaves no room side by side.
    Semantics(label: 'How do you want to find your works?', container: true, child: Wrap(spacing: 8, children: [
      ChoiceChip(label: const Text('By name'), selected: _byName,
        onSelected: (_) => setState(() { _byName = true; _problem = null; })),
      ChoiceChip(key: const Key('papers-orcid-way'), label: const Text('ORCID iD'), selected: !_byName,
        onSelected: (_) => setState(() { _byName = false; _problem = null; })),
    ])),
    const SizedBox(height: 12),
    if (_byName) TextField(key: const Key('papers-name'), controller: _name, maxLength: 100, textInputAction: TextInputAction.search,
      onSubmitted: (_) => _search(), decoration: const InputDecoration(labelText: 'Your name', counterText: ''))
    else TextField(key: const Key('papers-orcid'), controller: _orcid, maxLength: 60, autocorrect: false,
      enableSuggestions: false, onSubmitted: (_) => _importOrcid(), decoration: const InputDecoration(
        labelText: 'ORCID iD', counterText: '', helperText: 'Looks like 0000-0002-1825-0097.')),
    Buttons([FilledButton(key: const Key('papers-go'), onPressed: _busy ? null : _byName ? _search : _importOrcid,
      child: Text(_busy ? 'Working…' : _byName ? 'Search' : 'Import (unverified)'))]),
    if (_found case final found?) ...[
      const SizedBox(height: 12),
      Semantics(liveRegion: true, child: Text(found.isEmpty
        ? 'No author pages found. Try another spelling, or paste your ORCID iD instead.'
        : 'Author pages found. Pick yours.')),
      for (final a in found) Padding(padding: const EdgeInsets.only(top: 12), child: Column(
        crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(a.name.isEmpty ? a.id : a.name, style: Theme.of(context).textTheme.titleSmall),
          Quiet([if (a.institution.isNotEmpty) a.institution, countOf(a.works, 'work', 'works'), ?a.orcid].join(' · ')),
          if (a.topics.isNotEmpty) Text(a.topics.join(', ')),
          OutlinedButton(onPressed: _busy ? null : () => _import(a.id, a.name),
            child: Text('This is me: import (unverified)', semanticsLabel: 'This is me, ${a.name}: import, unverified')),
        ])),
    ],
  ];

  @override
  Widget build(BuildContext context) => Panel(title: 'Import your papers', children: [
    const Quiet('Paste your ORCID iD or find your author page in OpenAlex. Works imported this way are labelled '
      'unverified.'),
    const MoreWords(title: 'What is shared, and how unverified works are used', text: _shared),
    if (_loadError case final e?) PartProblem(text: "Couldn't load this", error: e, onRetry: _load)
    else if (_loading) const Padding(padding: EdgeInsets.all(12),
      child: Center(child: CircularProgressIndicator(semanticsLabel: 'Loading')))
    else if (_linked case final linked?) ..._link(linked)
    else ..._ways(),
    if (_problem case final p?) Padding(padding: const EdgeInsets.only(top: 8), child: ProblemText(p)),
    if (_done case final d?) Semantics(liveRegion: true,
      child: Padding(padding: const EdgeInsets.only(top: 8), child: Text(d))),
  ]);
}
