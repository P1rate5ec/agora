/// Secure messages of the member signed in on this phone: opens the archive once, keeps it for the screens, and
/// removes it when it must go (auth/device_wipe.dart).
library;

import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:path_provider/path_provider.dart';

import '../api/json_http.dart';
import '../auth/token_store.dart';
import 'api.dart';
import 'backup.dart';
import 'client.dart';
import 'enroll.dart';
import 'vault.dart';

class SecureMessages {
  SecureMessages(JsonHttp http, this._keys, {Future<Directory> Function()? folder})
    : api = SecureApi(http), _folder = folder ?? _appFolder;

  final SecureApi api;
  final TokenStore _keys;
  final Future<Directory> Function() _folder;
  Future<SecureDevice?>? _opening;
  SecureDevice? _open;

  static Future<Directory> _appFolder() async => Directory('${(await getApplicationSupportDirectory()).path}/securemsg');

  /// The open device, if any.
  SecureDevice? get device => _open;

  /// Null when this phone is not set up for [user]. Throws a `SecureError` when what is stored cannot be opened.
  Future<SecureDevice?> open(String user) {
    if (_open case final d? when d.userId == user && !d.isGone) return Future.value(d);
    return _opening ??= () async {
      close();
      final v = await Vault.open(await _folder(), _keys, user);
      return v == null ? null : _use(v);
    }().whenComplete(() => _opening = null);
  }

  SecureDevice _use(Vault v) {
    close();
    return _open = SecureDevice(api, v);
  }
  Future<SecureDevice> create(String user, String name) async {
    close();
    return _use(await createDevice(api, await _folder(), _keys, user, name));
  }
  Future<({SecureDevice device, bool newKey})> restore(String user, String name, BackupData data) async {
    close();
    final r = await restoreDevice(api, await _folder(), _keys, user, name, data);
    return (device: _use(r.vault), newKey: r.newKey);
  }

  int _screens = 0;

  /// A screen that shows secure messages came or went. With none left the archive is closed, so its key and the open
  /// conversations do not stay in memory.
  void enter() => _screens++;
  void leave() {
    if (--_screens == 0) close();
  }

  Future<bool> isSetUp(String user) async => Vault.exists(await _folder(), user);

  void close() {
    final d = _open;
    _open = null;
    d?.close();
  }

  /// Deletes the keys and every secure message of [user] from this phone. With [removeDevice] Agora is asked first to
  /// take the device off the account; that is best effort, the erasing is not.
  Future<void> erase(String user, {bool removeDevice = false}) async {
    if (removeDevice) {
      try {
        final d = await open(user);
        if (d != null && d.state.deviceState != 'removed') await api.revoke(d.state.deviceId).timeout(const Duration(seconds: 10));
      } on Object catch (e) {
        debugPrint('Agora secure messages: the device stays on the account ($e)');
      }
    }
    close();
    await Vault.erase(await _folder(), _keys, user);
  }

  /// Everyone's, when another member signs in here.
  Future<void> eraseAll() async {
    close();
    await Vault.eraseAll(await _folder(), _keys);
  }

  /// Erases disappearing messages whose time is up, also while the archive is not open.
  Future<void> purge(String user) async {
    final d = _open;
    if (d != null && d.userId == user) {
      await d.purge();
    } else if (_opening == null) {
      Vault.purgeClosed(await _folder(), user, DateTime.now().millisecondsSinceEpoch);
    }
  }
}
