import 'dart:async';
import 'dart:convert';
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../auth/token_store.dart';
import '../services.dart';
import '../widgets/loader.dart';
import '../widgets/parts.dart';
import 'cold_read_api.dart';
import 'feature_forms.dart';
import 'feature_parts.dart';

/// Half-written answers, so a restart of the app does not cost a reader their words. In the phone's secure store,
/// which is emptied at sign-out; dropped once sent, left or a day old. The abstract itself is never stored.
class ColdReadDrafts {
  ColdReadDrafts(this.store);

  final TokenStore store;
  static const key = 'agora.coldread.drafts';

  Future<Map<String, Object?>> _all() async {
    try {
      final all = jsonDecode(await store.read(key) ?? '{}') as Map<String, Object?>;
      final oldest = DateTime.now().subtract(const Duration(days: 1)).millisecondsSinceEpoch;
      return {for (final e in all.entries)
        if (e.value case {'at': final int at} when at > oldest) e.key: e.value};
    } catch (_) {
      return {}; // An unreadable draft is no draft.
    }
  }

  Future<Map<String, String>> load(String id) async => switch ((await _all())[id]) {
    {'answers': final Map<String, Object?> a} => {for (final e in a.entries) e.key: '${e.value}'}, _ => const {}};

  Future<void> save(String id, Map<String, String> answers) async => store.write(key, jsonEncode(
    {...await _all(), id: {'at': DateTime.now().millisecondsSinceEpoch, 'answers': answers}}));

  Future<void> forget(String id) async {
    final all = await _all()..remove(id);
    await (all.isEmpty ? store.delete(key) : store.write(key, jsonEncode(all)));
  }
}

/// One read: the text while the server's 60 seconds run, then four questions. The time left comes from the server, so
/// coming back (even after the app was closed) goes on where it was and never gives more time.
class ColdReadReader extends StatefulWidget {
  const ColdReadReader({super.key, required this.read, this.now = DateTime.now, this.stopwatch = Stopwatch.new});

  final ColdReadOpen read;

  /// The phone's clocks (set by tests).
  final DateTime Function() now;
  final Stopwatch Function() stopwatch;

  @override
  State<ColdReadReader> createState() => _ColdReadReaderState();
}

class _ColdReadReaderState extends State<ColdReadReader> with WidgetsBindingObserver {
  late ColdReadOpen _read = widget.read;
  late Stopwatch _watch;
  late DateTime _since;
  late int _left;
  Timer? _timer, _saving;
  bool _covered = false;
  bool _done = false;
  bool _thanks = false;
  bool _loaded = false;
  final _answers = {for (final k in coldReadQuestions.keys) k: TextEditingController()};

  ColdReadDrafts get _drafts => ColdReadDrafts(AgoraScope.of(context).store);
  bool get _over => _left <= 0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _run(widget.read);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_loaded) return;
    _loaded = true;
    unawaited(_drafts.load(_read.id).then((d) {
      if (!mounted) return;
      for (final e in d.entries) {
        if (_answers[e.key]?.text.isEmpty ?? false) _answers[e.key]!.text = e.value;
      }
    }));
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _timer?.cancel();
    _saving?.cancel();
    for (final c in _answers.values) {
      c.dispose();
    }
    super.dispose();
  }

  void _run(ColdReadOpen read) {
    _timer?.cancel();
    _read = read;
    _left = read.text.isEmpty ? 0 : read.secondsLeft;
    _watch = widget.stopwatch()..start();
    _since = widget.now();
    if (!_over) _timer = Timer.periodic(const Duration(milliseconds: 250), (_) => _tick());
  }

  void _tick() {
    // The stopwatch can stand still while the phone sleeps, and the phone's clock can be set back: the longer counts.
    final gone = math.max(_watch.elapsedMilliseconds, widget.now().difference(_since).inMilliseconds);
    final left = math.max(0, (_read.secondsLeft - gone / 1000).ceil());
    if (left == _left) return;
    setState(() => _left = left);
    if (_over) _forgetText();
  }

  void _forgetText() {
    _timer?.cancel();
    final r = _read;
    _read = ColdReadOpen(id: r.id, title: r.title, text: '', notice: r.notice, window: r.window, secondsLeft: 0,
      answerDeadline: r.answerDeadline, questions: r.questions);
  }

  /// The text is not shown in the phone's list of open apps, and the clock is set right on return.
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final covered = state != AppLifecycleState.resumed;
    if (covered) _saveNow();
    if (covered == _covered) return;
    setState(() => _covered = covered);
    if (!covered && !_over) unawaited(_sync());
  }

  Future<void> _sync() async {
    try {
      final now = await AgoraScope.of(context).features.coldRead.resume(_read.id);
      if (mounted && !_over) setState(() => _run(now));
    } catch (_) {
      // Offline: the phone's own clock goes on.
    }
  }

  void _changed(String _) {
    _saving?.cancel();
    _saving = Timer(const Duration(milliseconds: 500), _saveNow);
  }

  void _saveNow() {
    _saving?.cancel();
    final words = {for (final e in _answers.entries) if (e.value.text.trim().isNotEmpty) e.key: e.value.text};
    if (!_done && words.isNotEmpty) unawaited(_drafts.save(_read.id, words).catchError((Object _) {}));
  }

  Future<void> _finish(String said) async {
    _done = true;
    _saving?.cancel();
    final drafts = _drafts;
    Navigator.pop(context, said);
    try {
      await drafts.forget(_read.id);
    } catch (_) {
      // It goes away by itself after a day.
    }
  }

  Future<void> _leave(bool never) async {
    final api = AgoraScope.of(context).features.coldRead;
    if (await confirmAndRun(context, title: never ? 'Leave, and never read this author again?' : 'Leave without answering?',
        action: 'Leave', run: () => api.decline(_read.id, neverAgain: never)) && mounted) {
      await _finish(never ? 'Done. You will not be asked to read this author again.' : 'Passed on to someone else.');
    }
  }

  Future<void> _report() async {
    final api = AgoraScope.of(context).features.coldRead;
    final sent = await reportWith(context, title: 'Report this abstract', maxDetails: 400,
      send: (reason, details) => api.report(_read.id, reason, details));
    if (sent && mounted) await _finish('Reported. You will not be asked to read this author again.');
  }

  Future<void> _send() async {
    final answers = {for (final e in _answers.entries) e.key: e.value.text.trim()};
    if (answers.values.any((a) => a.length < 3)) {
      showAgoraSnack(context, 'Write a few words for each question. "No idea" is fine too.');
      return;
    }
    final api = AgoraScope.of(context).features.coldRead;
    if (await act(context, () => api.answer(_read.id, answers, thanksOk: _thanks)) && mounted) {
      await _finish('Thank you. The author can see what you understood.');
    }
  }

  @override
  Widget build(BuildContext context) => PopScope(
    onPopInvokedWithResult: (popped, _) { if (popped) _saveNow(); },
    child: Scaffold(appBar: AppBar(title: Text(_over ? 'What did you understand?' : 'Cold Read')),
      body: SafeArea(child: ListView(key: ValueKey(_over), padding: const EdgeInsets.all(16), children: [
        ..._over ? _questions(context) : _reading(context),
        const Divider(height: 32),
        Wrap(spacing: 8, children: [
          TextButton(onPressed: _report, child: const Text('Report this abstract')),
          TextButton(onPressed: () => _leave(false), child: const Text('Stop here')),
          TextButton(onPressed: () => _leave(true), child: const Text('Never this author again')),
        ]),
      ]))));

  List<Widget> _reading(BuildContext context) => [
    Text('$_left s', key: const Key('coldread-timer'), semanticsLabel: '$_left seconds left',
      style: Theme.of(context).textTheme.headlineMedium),
    const SizedBox(height: 8),
    ExcludeSemantics(child: LinearProgressIndicator(value: _read.window <= 0 ? 0 : math.min(1, _left / _read.window))),
    if (_left <= 30) Semantics(liveRegion: true, label: _left <= 10 ? '10 seconds left' : '30 seconds left',
      child: const SizedBox(height: 1, width: 1)),
    const SizedBox(height: 16),
    if (_covered) const Text('The text is hidden while you are away. The clock is still running.')
    else ...[
      Semantics(header: true, child: Text(_read.title.isEmpty ? 'Untitled' : _read.title,
        style: Theme.of(context).textTheme.titleMedium)),
      const SizedBox(height: 8),
      Text(_read.text, style: Theme.of(context).textTheme.bodyLarge),
    ],
    if (_read.notice.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 12), child: Quiet(_read.notice)),
  ];

  List<Widget> _questions(BuildContext context) => [
    Semantics(liveRegion: true, child: const Text('The text is gone. Answer from memory, in your own words. A sentence '
      'each is enough, and "no idea" helps the author too.')),
    if (_read.answerDeadline != null) Quiet('You can answer until ${dayTimeText(context, _read.answerDeadline)}.'),
    for (final e in _answers.entries) Field(label: _read.questions[e.key]!, controller: e.value, maxLength: 2000, lines: 2,
      onChanged: _changed),
    CheckboxListTile(contentPadding: EdgeInsets.zero, controlAffinity: ListTileControlAffinity.leading, value: _thanks,
      title: const Text('The author may thank me by name'),
      subtitle: const Text('Only if my reading helps. Without this they never learn who I am.'),
      onChanged: (v) => setState(() => _thanks = v ?? false)),
    BusyButton('Send to the author', busyLabel: 'Sending…', look: ButtonLook.filled, onPressed: _send),
  ];
}
