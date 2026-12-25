import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';

import '../model/binding.dart';
import '../model/settings.dart' show ThemeSetting;
import 'auth/token_store.dart';

/// The looks of the app, the same four as on the web (web/src/components/ThemeToggle.tsx).
enum AgoraLook {
  system('System', 'Follows this phone'),
  dusk('Dusk', 'Agora’s own dark theme'),
  light('Light', 'Dark words on white'),
  sumi('Sumi', 'Ink on black');

  const AgoraLook(this.label, this.words);

  final String label;
  final String words;

  ThemeMode get mode => switch (this) { system => ThemeMode.system, light => ThemeMode.light, _ => ThemeMode.dark };

  /// The chat's own setting for the same choice (it has no Sumi).
  ThemeSetting? get chat => switch (this) { system => null, light => ThemeSetting.light, _ => ThemeSetting.dark };
}

/// The look chosen on this phone. It says nothing about a member, so it stays when somebody signs out
/// (auth/device_wipe.dart).
class Appearance extends ValueNotifier<AgoraLook> {
  Appearance(this._store) : super(AgoraLook.system) {
    unawaited(_read());
  }

  static const storeKey = 'agora.look';

  final TokenStore _store;
  bool _chosen = false;

  Future<void> _read() async {
    try {
      final saved = await _store.read(storeKey);
      if (!_chosen) value = AgoraLook.values.asNameMap()[saved] ?? AgoraLook.system;
    } on Object {
      // The phone's own look until the store can be read.
    }
  }

  Future<void> choose(AgoraLook look) async {
    _chosen = true;
    value = look;
    await _store.write(storeKey, look.name);
    try {
      await (await ZulipBinding.instance.getGlobalStore()).settings.setThemeSetting(look.chat);
    } on Object catch (e) {
      debugPrint('Agora look: chat keeps its own (${e.runtimeType})');
    }
  }
}
