import 'package:material_ui/material_ui.dart';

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

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_started) {
      _started = true;
      _connect();
    }
  }

  Future<void> _connect() async {
    final s = AgoraScope.of(context);
    setState(() { _state = _ChatState.connecting; _error = null; });
    try {
      if (!await s.chat.hasAccount()) {
        await s.chat.add(await s.agora.chatSession());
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
