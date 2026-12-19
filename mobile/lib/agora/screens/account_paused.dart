import 'package:material_ui/material_ui.dart';

import '../api/agora_models.dart';
import '../services.dart';
import '../widgets/errors.dart';

/// Shown instead of the tabs when the account cannot be used right now:
/// the member switched it off or asked for deletion (they can keep it), or
/// Agora has paused it. Every other route is refused in these states, so
/// without this screen the member would only see errors.
class AccountPausedScreen extends StatefulWidget {
  const AccountPausedScreen({super.key, required this.account, required this.onKept, required this.onSignOut});

  final AgoraAccount account;

  /// The account is active again: check and open the app.
  final VoidCallback onKept;
  final VoidCallback onSignOut;

  @override
  State<AccountPausedScreen> createState() => _AccountPausedScreenState();
}

String _day(DateTime d) {
  const months = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September',
    'October', 'November', 'December'];
  final l = d.toLocal();
  return '${l.day} ${months[l.month - 1]} ${l.year}';
}

class _AccountPausedScreenState extends State<AccountPausedScreen> {
  bool _busy = false;

  Future<void> _keep() async {
    setState(() => _busy = true);
    try {
      await AgoraScope.of(context).agora.keepAccount(
        deletionScheduled: widget.account.deletionScheduledAt != null);
      widget.onKept();
    } catch (e) {
      if (mounted) showAgoraError(context, e, doing: 'keep your account');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final a = widget.account;
    final theme = Theme.of(context);
    final byMember = a.isDeactivated;
    final (title, body) = switch ((byMember, a.deletionScheduledAt)) {
      (true, final DateTime at) => ('Your account is set to be deleted',
        'It is switched off now and will be deleted on ${_day(at)}. Nobody can see your profile or contact '
        'you meanwhile. To stop the deletion, keep your account before then.'),
      (true, null) => ('Your account is switched off',
        'Nobody can see your profile or contact you while it is off. Switch it back on to use Agora again.'),
      _ => ('Your account is paused',
        'You cannot use Agora with this account for now. If you think this is a mistake, contact Agora '
        'support from the website.'),
    };
    return Scaffold(body: SafeArea(child: Center(child: SingleChildScrollView(
      padding: const EdgeInsets.all(32),
      child: Column(mainAxisSize: MainAxisSize.min, children: [
        Icon(Icons.pause_circle_outline_rounded, size: 40, color: theme.colorScheme.onSurfaceVariant),
        const SizedBox(height: 12),
        Text(title, textAlign: TextAlign.center, style: theme.textTheme.titleLarge),
        const SizedBox(height: 8),
        Text(body, textAlign: TextAlign.center, style: theme.textTheme.bodyMedium),
        const SizedBox(height: 24),
        if (byMember) FilledButton(key: const Key('keep-account'), onPressed: _busy ? null : _keep,
          child: Text(a.deletionScheduledAt != null ? 'Keep my account' : 'Switch my account back on')),
        TextButton(key: const Key('paused-sign-out'), onPressed: _busy ? null : widget.onSignOut,
          child: const Text('Sign out')),
      ])))));
  }
}
