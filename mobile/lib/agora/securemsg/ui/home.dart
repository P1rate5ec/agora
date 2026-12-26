/// Secure messages: messages Agora itself cannot read (web: app/(app)/secure/page.tsx). The keys live in this phone's
/// keychain, so there is no passphrase to type here; the phone's own lock guards them.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../auth/device_wipe.dart' show deviceOwnerKey;
import '../../features/launch_features.dart' show Feature;
import '../../services.dart';
import '../../widgets/errors.dart' show AgoraErrorState;
import '../api.dart';
import '../client.dart';
import '../errors.dart';
import '../session.dart';
import 'inbox.dart';
import 'pending.dart';
import 'setup.dart';

class SecureMessagesScreen extends StatefulWidget {
  const SecureMessagesScreen({super.key});

  @override
  State<SecureMessagesScreen> createState() => _SecureMessagesScreenState();
}

class _SecureMessagesScreenState extends State<SecureMessagesScreen> with WidgetsBindingObserver {
  SecureMessages? _secure;
  String? _owner;
  SecureConfig? _config;
  SecureDevice? _device;

  /// What is stored here cannot be opened: the member restores a backup or starts again.
  String? _damaged;
  Object? _error;
  String? _note;
  bool _loading = true;
  Timer? _purge;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    // Disappearing messages go on time while this screen is open.
    _purge = Timer.periodic(const Duration(seconds: 20), (_) => _purgeNow());
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_secure != null) return;
    _secure = AgoraScope.of(context).secure..enter();
    unawaited(_load());
  }

  @override
  void dispose() {
    _purge?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    _device?.removeListener(_onDevice);
    _secure?.leave();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _purgeNow();
  }

  void _purgeNow() {
    final owner = _owner;
    if (owner != null) unawaited(_secure!.purge(owner).catchError((Object _) {}));
  }

  Future<void> _load() async {
    final s = AgoraScope.of(context);
    setState(() { _loading = true; _error = null; _damaged = null; });
    try {
      // The marker written at sign-in, so messages already here can be read without a connection.
      final owner = _owner = await s.store.read(deviceOwnerKey) ?? (await s.agora.me()).userId;
      await s.secure.purge(owner);
      SecureDevice? device;
      String? damaged;
      try {
        device = await s.secure.open(owner);
      } on Object catch (e) {
        final known = toSecureError(e);
        if (known.code != 'damaged') rethrow;
        damaged = known.message;
      }
      SecureConfig config;
      try {
        config = await s.secure.api.config();
      } on Object {
        if (device == null) rethrow; // making keys needs Agora anyway
        config = const SecureConfig.offline();
      }
      if (!mounted) return;
      _use(device);
      setState(() { _config = config; _damaged = damaged; _loading = false; });
    } on Object catch (e) {
      if (mounted) setState(() { _error = e; _loading = false; });
    }
  }

  void _use(SecureDevice? d) {
    _device?.removeListener(_onDevice);
    _device = d?..addListener(_onDevice);
  }
  void _onDevice() {
    if (!mounted) return;
    if (_device?.isGone ?? false) _use(null);
    setState(() {});
  }

  void _ready(SecureDevice d, String? note) => setState(() {
    _use(d);
    _damaged = null;
    _note = note;
  });

  /// The member removed this device: its keys and messages go too.
  Future<void> _erase() async {
    Navigator.of(context).popUntil((r) => r == ModalRoute.of(context) || r.isFirst);
    await _secure!.erase(_owner!);
    if (mounted) setState(() => _note = 'This device and its messages were removed from this phone.');
  }

  @override
  Widget build(BuildContext context) {
    final features = AgoraScope.of(context).launchFeatures;
    return ListenableBuilder(listenable: features, builder: (context, _) {
      final d = _device, config = _config;
      if (!features.isOn(Feature.secureMessages) || (config != null && !config.suites.contains('openpgp'))) {
        return _plain(const Center(child: Padding(padding: EdgeInsets.all(24),
          child: Text('Secure messages are not available right now.', textAlign: TextAlign.center))));
      }
      if (_loading) return _plain(const Center(child: CircularProgressIndicator()));
      if (_error case final e?) return _plain(AgoraErrorState(error: toSecureError(e).message, title: "Couldn't open secure messages", onRetry: _load));
      if (d == null) {
        return _plain(SetupView(key: ValueKey(_damaged), owner: _owner!, damaged: _damaged, note: _note, onReady: _ready));
      }
      return d.state.deviceState == 'pending'
        ? PendingScreen(device: d, waitHours: config!.recoveryWaitHours, note: _note, onRemoved: _erase)
        : InboxScreen(device: d, config: config!, note: _note, onRemoved: _erase);
    });
  }

  Widget _plain(Widget body) => Scaffold(appBar: AppBar(title: const Text('Secure messages')), body: SafeArea(top: false, child: body));
}

/// What this protects, and what it does not. Shown before setting up, and any time from the menu.
class AboutSecureMessages extends StatelessWidget {
  const AboutSecureMessages({super.key});

  static const caution = 'New, and not yet checked by outside security experts. If a leak would do serious harm, do not rely on it alone.';
  static const _points = [
    'Messages are encrypted on this phone. Only the devices of the people you write to can open them. Agora keeps the encrypted '
      'copy until it is picked up, then deletes it.',
    'Agora still sees who writes to whom and when, roughly how long a message is, and who is in which group.',
    'The first time you write to someone, you rely on Agora to give you the right keys. Comparing the safety number settles that. '
      'After that, a changed key stops sending until you decide.',
    'Messages here are locked with a key in this phone’s keychain. Anyone who can unlock your phone and open Agora can read them, '
      'so use a phone passcode.',
    'Whoever gets a device’s keys can read the messages on it. They could also open encrypted messages they recorded earlier '
      '(there is no “forward secrecy”).',
    'Disappearing messages are deleted by the devices that got them. Nothing stops someone from copying one first.',
  ];

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('What this protects')),
    body: ListView(padding: const EdgeInsets.all(16), children: [
      const Text(caution, style: TextStyle(fontWeight: FontWeight.w600)),
      for (final p in _points) Padding(padding: const EdgeInsets.only(top: 14), child: Row(
        crossAxisAlignment: CrossAxisAlignment.start, children: [
          const ExcludeSemantics(child: Text('•  ')), Expanded(child: Text(p))])),
    ]));
}
