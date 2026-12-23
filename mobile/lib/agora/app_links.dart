import 'dart:convert';

import 'package:flutter/foundation.dart';

import 'api/admission.dart' show normaliseInviteCode;
import 'auth/token_store.dart';
import 'screens/support.dart' show agoraWebUrl, webPage;

/// A link to Agora's website that the phone handed to the app instead of the browser (Android app links, iOS
/// universal links). Only builds with `AGORA_WEB_URL`, and only that address: see README.md, "Links that open the app".
sealed class AppLinkOpened {
  const AppLinkOpened();
}

/// `/invite#code=...`: an invite to Agora itself. [code] is null when the link was cut short.
class InviteOpened extends AppLinkOpened {
  const InviteOpened(this.code);

  final String? code;
}

/// `/join/...`: a group's invite link, kept whole ([parseGroupLink] reads it).
class GroupLinkOpened extends AppLinkOpened {
  const GroupLinkOpened(this.link);

  final String link;
}

/// Whether [uri] is on Agora's own website (this build's `AGORA_WEB_URL`).
bool isAgoraWeb(Uri uri, {String base = agoraWebUrl}) {
  final home = webPage('', base: base);
  return home != null && uri.scheme == home.scheme && uri.host == home.host && uri.port == home.port;
}

/// Null: not one of ours.
AppLinkOpened? parseAppLink(Uri uri, {String base = agoraWebUrl}) {
  if (!isAgoraWeb(uri, base: base)) return null;
  final path = uri.path.replaceFirst(RegExp(r'/+$'), '');
  if (path == webPage('/invite', base: base)!.path) {
    // In the part after # on purpose: that part is never sent to a server (web: lib/auth/invite.ts).
    var after = uri.fragment.isNotEmpty ? uri.fragment : uri.query;
    try {
      after = Uri.decodeComponent(after);
    } catch (_) {
      // Read as it is.
    }
    return InviteOpened(normaliseInviteCode(after));
  }
  final join = webPage('/join/', base: base)!.path;
  if (path.startsWith(join) && path.length > join.length) return GroupLinkOpened('$uri');
  return null;
}

/// What such links left to do. An invite waits through sign-up, which can include closing the app to read an e-mail,
/// so it is kept in the phone's secure storage for [keepInvite]; a group link waits in memory until the member is in.
class PendingLinks extends ChangeNotifier {
  PendingLinks(this._store, {DateTime Function()? now}) : _now = now ?? DateTime.now;

  final TokenStore _store;
  final DateTime Function() _now;

  static const storeKey = 'agora.invite.pending';
  static const keepInvite = Duration(days: 2);

  String? _invite, _group;
  bool _cutShort = false;

  /// The invite code to use at the door.
  String? get invite => _invite;

  /// The group link to open once the member is in.
  String? get group => _group;

  /// An invite link was opened that holds no complete code.
  bool get cutShort => _cutShort;

  /// Done once an invite kept from an earlier start has been read back.
  late final Future<void> restored = _restore();

  Future<void> _restore() async {
    try {
      final kept = await _store.read(storeKey);
      if (kept == null || _invite != null) return;
      final j = jsonDecode(kept) as Map;
      final code = normaliseInviteCode('${j['code']}');
      if (code != null && _now().millisecondsSinceEpoch < (j['until'] as int)) {
        _invite = code;
        notifyListeners();
      } else {
        await _store.delete(storeKey);
      }
    } catch (_) {
      // Unreadable: the link can be opened again, or the code typed.
    }
  }

  void open(AppLinkOpened link) {
    switch (link) {
      case InviteOpened(:final code):
        _cutShort = code == null;
        if (code != null) {
          _invite = code;
          _keep(code);
        }
      case GroupLinkOpened(:final link): _group = link;
    }
    notifyListeners();
  }

  Future<void> _keep(String code) async {
    try {
      await _store.write(storeKey,
        jsonEncode({'code': code, 'until': _now().add(keepInvite).millisecondsSinceEpoch}));
    } catch (_) {
      // Still known until the app closes.
    }
  }

  /// Used, refused, or not needed.
  Future<void> forgetInvite() async {
    _invite = null;
    _cutShort = false;
    try {
      await _store.delete(storeKey);
    } catch (_) {
      // It lapses by itself.
    }
  }

  /// The group link, once: whoever opens it takes it.
  String? takeGroup() {
    final g = _group;
    _group = null;
    return g;
  }

  /// At sign-out.
  Future<void> clear() {
    _group = null;
    return forgetInvite();
  }
}
