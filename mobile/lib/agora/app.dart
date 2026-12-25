import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../widgets/app.dart' show ZulipApp;
import 'app_links.dart';
import 'appearance.dart';
import 'auth/device_wipe.dart';
import 'auth/sign_in_screen.dart';
import 'auth/token_provider.dart' show KeycloakTokenProvider;
import 'api/agora_models.dart' show AgoraAccount, TermsState;
import 'screens/support.dart' show agoraWebUrl;
import 'chat/chat_host.dart';
import 'chat/open_chat.dart' show ChatOpenedObserver;
import 'config.dart';
import 'screens/account_paused.dart';
import 'screens/onboarding.dart';
import 'services.dart';
import 'shell.dart';
import 'theme.dart';
import 'widgets/errors.dart';

/// Root widget of the Agora app. Wraps Zulip's [ZulipApp] in the
/// Chats tab of [AgoraShell]. Wired in from `lib/main.dart` (one-line edit).
class AgoraApp extends StatefulWidget {
  const AgoraApp({super.key, this.services, this.chats, this.webBase = agoraWebUrl});

  /// Injected in tests; built from `--dart-define`s otherwise.
  final AgoraServices? services;

  /// Chats tab content; defaults to Zulip's app.
  final Widget? chats;

  /// Agora's website (`AGORA_WEB_URL`); given in tests.
  final String webBase;

  @override
  State<AgoraApp> createState() => _AgoraAppState();
}

class _AgoraAppState extends State<AgoraApp> with WidgetsBindingObserver {
  late final AgoraServices _services =
    widget.services ?? AgoraServices.fromConfig(AgoraConfig.fromEnvironment());

  /// One instance for the life of the app: its observer must not be swapped on a rebuild.
  final Widget _chats = AgoraChatHost(child: ZulipApp(navigatorObservers: [ChatOpenedObserver()]));

  @override
  void initState() {
    super.initState();
    // Before the navigators below register theirs, so a link to Agora's website never reaches them as a route name.
    WidgetsBinding.instance.addObserver(this);
    final launchedBy = Uri.tryParse(WidgetsBinding.instance.platformDispatcher.defaultRouteName);
    if (launchedBy != null) _open(launchedBy);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  void _open(Uri uri) {
    if (parseAppLink(uri, base: widget.webBase) case final link?) _services.links.open(link);
  }

  @override
  Future<bool> didPushRouteInformation(RouteInformation routeInformation) async {
    if (!isAgoraWeb(routeInformation.uri, base: widget.webBase)) return false;
    _open(routeInformation.uri);
    return true;
  }

  @override
  Widget build(BuildContext context) => AgoraScope(
    services: _services,
    child: ValueListenableBuilder<AgoraLook>(valueListenable: _services.appearance, builder: (context, look, _) =>
      MaterialApp(
        title: AgoraBrand.name,
        debugShowCheckedModeBanner: false,
        theme: AgoraBrand.theme(Brightness.light),
        darkTheme: AgoraBrand.theme(Brightness.dark, look == AgoraLook.sumi ? AgoraPalette.sumi : null),
        themeMode: look.mode,
        home: AgoraGate(chats: widget.chats ?? _chats, webBase: widget.webBase))));
}

/// Shows onboarding until the account has passed the age check and the member has finished the profile
/// steps or put them off (the server's `needs_onboarding`), then the shell.
class AgoraGate extends StatefulWidget {
  const AgoraGate({super.key, required this.chats, this.webBase = agoraWebUrl});

  final Widget chats;
  final String webBase;

  @override
  State<AgoraGate> createState() => _AgoraGateState();
}

enum _GateState { loading, signIn, onboarding, paused, ready, error }

class _AgoraGateState extends State<AgoraGate> {
  _GateState _state = _GateState.loading;
  bool _needsAdult = true;

  /// The member finished the profile steps, or put them off, and the server took it: they are in for this session
  /// whatever it still lists as missing (they must never be sent round the same steps again).
  bool _leftSteps = false;

  /// "I'll finish this later" was chosen: the shell shows a reminder.
  bool _remind = false;
  TermsState _terms = const TermsState();
  Object? _error;
  AgoraAccount? _paused;

  AgoraServices? _services;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final s = AgoraScope.of(context);
    if (!identical(s, _services)) {
      _services?.tokens.removeListener(_onAuthChanged);
      _services?.ageCheckRequired.removeListener(_onAgeCheckRequired);
      _services = s
        ..tokens.addListener(_onAuthChanged)
        ..ageCheckRequired.addListener(_onAgeCheckRequired);
    }
    if (_state == _GateState.loading) _start();
  }

  @override
  void dispose() {
    _services?.tokens.removeListener(_onAuthChanged);
    _services?.ageCheckRequired.removeListener(_onAgeCheckRequired);
    super.dispose();
  }

  /// A screen was refused because the age check is not done (e.g. a staff reset): back to the age step.
  void _onAgeCheckRequired() {
    if (!mounted || _state != _GateState.ready) return;
    Navigator.of(context).popUntil((r) => r.isFirst);
    setState(() { _needsAdult = true; _state = _GateState.onboarding; });
  }

  /// Signed out elsewhere (Settings, or a refresh that failed): back to sign-in.
  void _onAuthChanged() async {
    final s = _services!;
    if (!s.tokens.interactive || _state == _GateState.signIn) return;
    if (await s.tokens.accessToken() == null && mounted) {
      setState(() => _state = _GateState.signIn);
    }
  }

  Future<void> _start() async {
    final s = AgoraScope.of(context);
    if (s.tokens.interactive && !await s.tokens.restore()) {
      if (mounted) setState(() => _state = _GateState.signIn);
      return;
    }
    await _check();
  }

  Future<void> _check() async {
    final services = AgoraScope.of(context);
    final api = services.agora;
    try {
      final me = await api.me();
      // Data left by another member (or of unknown owner) is wiped before anything is shown (audit N6).
      await claimDeviceFor(services, me.userId, keep: {KeycloakTokenProvider.storeKey, PendingLinks.storeKey});
      if (me.isDeactivated || me.ageHold) {
        // A switched-off or paused account is refused on every other route: say so, and offer the way back.
        if (mounted) setState(() { _paused = me; _state = _GateState.paused; });
        return;
      }
      if (!me.ageChecked) {
        // Every other route answers 403 until the age check is done (core/auth.py UNCHECKED_ROUTES), so
        // the age step comes first and nothing else is asked of the server yet.
        if (mounted) setState(() { _needsAdult = true; _state = _GateState.onboarding; });
        return;
      }
      final ob = await api.onboarding();
      if (!mounted) return;
      setState(() {
        _needsAdult = false;
        _terms = me.terms;
        _remind = ob.deferred;
        _state = ob.needsOnboarding && !_leftSteps ? _GateState.onboarding : _GateState.ready;
      });
      // Disappearing messages go on time, whether or not secure messages are opened.
      unawaited(services.secure.purge(me.userId).catchError((Object _) {}));
      // Register for push once signed in (no-op without a token source).
      unawaited(services.push.start());
      // Which non-core features to show (core only until known, or if the server has no answer).
      unawaited(services.launchFeatures.refresh());
    } catch (e) {
      if (!mounted) return;
      if (isAgeCheckRequired(e)) {
        setState(() { _needsAdult = true; _state = _GateState.onboarding; });
        return;
      }
      setState(() { _error = e; _state = _GateState.error; });
    }
  }

  /// After the age step: check again, so the profile steps follow only if the server lists them.
  void _afterAge() {
    setState(() => _state = _GateState.loading);
    _check();
  }

  /// After Finish or "I'll finish this later".
  void _afterSteps() {
    _leftSteps = true;
    _afterAge();
  }

  void _signedIn() {
    _leftSteps = false; // maybe someone else
    _afterAge();
  }

  /// From the reminder: the same steps on top of the app, then see whether the reminder is still needed.
  Future<void> _continueSteps() async {
    final api = AgoraScope.of(context).agora;
    await Navigator.of(context).push(MaterialPageRoute<void>(builder: (c) => OnboardingFlow(
      needsAdultConfirm: false, onDone: () => Navigator.of(c).pop())));
    try {
      final ob = await api.onboarding();
      if (mounted) setState(() => _remind = ob.deferred);
    } catch (_) {
      // The reminder stays; nothing is lost.
    }
  }

  @override
  Widget build(BuildContext context) => switch (_state) {
    _GateState.loading => const Scaffold(body: Center(child: CircularProgressIndicator())),
    _GateState.signIn => SignInScreen(onSignedIn: _signedIn),
    _GateState.onboarding => OnboardingFlow(key: ValueKey(_needsAdult), needsAdultConfirm: _needsAdult,
      onAgeConfirmed: _afterAge, onDone: _afterSteps),
    _GateState.paused => AccountPausedScreen(account: _paused!,
      onKept: () {
        setState(() => _state = _GateState.loading);
        _check();
      },
      onSignOut: () async {
        await signOutAndWipe(_services!);
        if (mounted) setState(() => _state = _GateState.signIn);
      }),
    _GateState.ready => AgoraShell(chats: widget.chats, onFinishProfile: _remind ? _continueSteps : null,
      terms: _terms, webBase: widget.webBase),
    // No way past this screen without a working account: every tab needs it.
    _GateState.error => Scaffold(body: SafeArea(child: Column(children: [
      Expanded(child: AgoraErrorState(error: _error ?? '', title: "Couldn't open Agora",
        onRetry: () {
          setState(() => _state = _GateState.loading);
          _check();
        })),
      if (_services?.tokens.interactive ?? false) Padding(padding: const EdgeInsets.only(bottom: 16),
        child: TextButton(onPressed: () async {
          await signOutAndWipe(_services!);
          if (mounted) setState(() => _state = _GateState.signIn);
        }, child: const Text('Sign out'))),
    ]))),
  };
}
