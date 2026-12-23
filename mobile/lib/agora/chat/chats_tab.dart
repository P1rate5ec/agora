import 'package:material_ui/material_ui.dart';

import '../../model/binding.dart';
import '../services.dart';
import '../widgets/agora_mark.dart';
import '../widgets/errors.dart';

/// The Chats tab. The chat app ([chats]) is shown only once this phone holds the member's chat account,
/// which Agora hands over with the member's Agora sign-in (`POST /v1/chat/session`): members never see
/// the chat engine's own "add an account" or log-in screens. Until then, an Agora screen says what is
/// happening, with a retry when it could not be done.
class AgoraChatsTab extends StatefulWidget {
  const AgoraChatsTab({super.key, required this.chats});

  final Widget chats;

  @override
  State<AgoraChatsTab> createState() => _AgoraChatsTabState();
}

enum _ChatState { connecting, ready, error }

class _AgoraChatsTabState extends State<AgoraChatsTab> {
  _ChatState _state = _ChatState.connecting;
  Object? _error;
  bool _started = false;
  Listenable? _lost;
  DateTime? _replacedAt;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _connect();
    }
    final lost = AgoraScope.of(context).chat.lost;
    if (!identical(lost, _lost)) {
      _lost?.removeListener(_onLost);
      _lost = lost..addListener(_onLost);
    }
  }

  @override
  void dispose() {
    _lost?.removeListener(_onLost);
    super.dispose();
  }

  /// The key on this phone stopped working (signed out everywhere on another device, and signed in here again):
  /// get a new one. If that one is refused too, straight away, stop and say so instead of going round.
  void _onLost() {
    if (!mounted) return;
    final last = _replacedAt, now = ZulipBinding.instance.utcNow();
    if (last != null && now.difference(last) < const Duration(minutes: 1)) {
      setState(() { _state = _ChatState.error; _error = null; });
      return;
    }
    _replacedAt = now;
    _connect();
  }

  Future<void> _connect() async {
    final s = AgoraScope.of(context);
    setState(() { _state = _ChatState.connecting; _error = null; });
    try {
      final signIn = s.tokens.signIns;
      final has = await s.chat.hasAccount();
      if (!has || s.chatFetchedFor != signIn) {
        try {
          await s.chat.add(await s.agora.chatSession());
          s.chatFetchedFor = signIn;
        } catch (_) {
          if (!has) rethrow; // else open with the key we have: if it no longer works, [_onLost] follows
        }
      }
      if (mounted) setState(() => _state = _ChatState.ready);
    } catch (e) {
      if (mounted) setState(() { _state = _ChatState.error; _error = e; });
    }
  }

  @override
  Widget build(BuildContext context) => switch (_state) {
    _ChatState.ready => widget.chats,
    _ChatState.connecting => Scaffold(body: SafeArea(child: Center(child: Column(
      mainAxisSize: MainAxisSize.min, children: [
        const AgoraMark(size: 48),
        const SizedBox(height: 20),
        const SizedBox.square(dimension: 24, child: CircularProgressIndicator(strokeWidth: 2.5)),
        const SizedBox(height: 16),
        Text('Opening your chats…', style: Theme.of(context).textTheme.bodyMedium),
      ])))),
    _ChatState.error => Scaffold(appBar: AppBar(title: const Text('Chats')),
      body: AgoraErrorState(key: const Key('chats-error'), error: _error ?? '',
        title: "Couldn't open your chats", onRetry: _connect)),
  };
}
