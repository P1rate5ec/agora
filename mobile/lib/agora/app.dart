import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../widgets/app.dart' show ZulipApp;
import 'auth/device_wipe.dart';
import 'auth/sign_in_screen.dart';
import 'auth/token_provider.dart' show KeycloakTokenProvider;
import 'api/agora_models.dart' show AgoraAccount;
import 'chat/open_chat.dart' show ChatOpenedObserver;
import 'config.dart';
import 'screens/account_paused.dart';
import 'screens/onboarding.dart';
import 'services.dart';
import 'shell.dart';
import 'theme.dart';
import 'widgets/errors.dart';

/// Root widget of the Agora app. Wraps Zulip's unmodified [ZulipApp] in the
/// Chats tab of [AgoraShell]. Wired in from `lib/main.dart` (one-line edit).
class AgoraApp extends StatefulWidget {
  const AgoraApp({super.key, this.services, this.chats});

  /// Injected in tests; built from `--dart-define`s otherwise.
  final AgoraServices? services;

  /// Chats tab content; defaults to Zulip's app.
  final Widget? chats;

  @override
  State<AgoraApp> createState() => _AgoraAppState();
}

class _AgoraAppState extends State<AgoraApp> {
  late final AgoraServices _services =
    widget.services ?? AgoraServices.fromConfig(AgoraConfig.fromEnvironment());

  /// One instance for the life of the app: its observer must not be swapped on a rebuild.
  final Widget _chats = ZulipApp(navigatorObservers: [ChatOpenedObserver()]);

  @override
  Widget build(BuildContext context) => AgoraScope(
    services: _services,
    child: MaterialApp(
      title: AgoraBrand.name,
      debugShowCheckedModeBanner: false,
      theme: AgoraBrand.theme(Brightness.light),
      darkTheme: AgoraBrand.theme(Brightness.dark),
      home: AgoraGate(chats: widget.chats ?? _chats)));
}

/// Shows onboarding until the account has passed the age check and the required
/// profile steps are done, then the shell.
class AgoraGate extends StatefulWidget {
  const AgoraGate({super.key, required this.chats});

  final Widget chats;

  @override
  State<AgoraGate> createState() => _AgoraGateState();
}

enum _GateState { loading, signIn, onboarding, paused, ready, error }

class _AgoraGateState extends State<AgoraGate> {
  _GateState _state = _GateState.loading;
  bool _needsAdult = true;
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
      await claimDeviceFor(services, me.userId, keep: {KeycloakTokenProvider.storeKey});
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
        _state = ob.completed ? _GateState.ready : _GateState.onboarding;
      });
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

  /// After the age step (or the whole onboarding) is done: check again, so the profile steps
  /// follow only if the server still lists them.
  void _afterOnboarding() {
    setState(() => _state = _GateState.loading);
    _check();
  }

  @override
  Widget build(BuildContext context) => switch (_state) {
    _GateState.loading => const Scaffold(body: Center(child: CircularProgressIndicator())),
    _GateState.signIn => SignInScreen(onSignedIn: () {
      setState(() => _state = _GateState.loading);
      _check();
    }),
    _GateState.onboarding => OnboardingFlow(key: ValueKey(_needsAdult), needsAdultConfirm: _needsAdult,
      onAgeConfirmed: _afterOnboarding, onDone: _afterOnboarding),
    _GateState.paused => AccountPausedScreen(account: _paused!,
      onKept: () {
        setState(() => _state = _GateState.loading);
        _check();
      },
      onSignOut: () async {
        await signOutAndWipe(_services!);
        if (mounted) setState(() => _state = _GateState.signIn);
      }),
    _GateState.ready => AgoraShell(chats: widget.chats),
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
