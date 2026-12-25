/// The sealed archive on this phone: one small database per member, in the app's private folder. A random 256-bit key,
/// kept in the phone's keychain (this device only, never in a backup of the phone), encrypts every record on its own,
/// so one more message never rewrites the others. A change is stored in one durable transaction, or not at all.
///
/// Readable without that key (by someone who gets at the app's private files): how many messages and conversations
/// there are, their rough sizes and order, and when disappearing messages end, so they are erased without opening it.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:cryptography/cryptography.dart' show AesGcm, Hmac, SecretBox, SecretBoxAuthenticationError, SecretKey;
import 'package:sqlite3/sqlite3.dart';

import '../api/json_http.dart' show Json, obj;
import '../auth/token_store.dart';
import 'base.dart';
import 'models.dart';
import 'openpgp/bytes.dart' show be;
import 'openpgp/keys.dart' show OwnKey;

/// What one [Vault.commit] stores besides the state.
class Changes {
  const Changes({this.put = const [], this.drop = const [], this.seen = const {}, this.hold = const {}, this.unhold = const []});

  final List<StoredMessage> put;

  /// Message keys to delete.
  final List<String> drop;

  /// Message key -> when it was seen (the replay check).
  final Map<String, int> seen;
  final Map<String, HeldItem> hold;
  final List<String> unhold;

  bool get isEmpty => put.isEmpty && drop.isEmpty && seen.isEmpty && hold.isEmpty && unhold.isEmpty;
}

/// Seen messages are remembered a little longer than a message may be in transit (at least 32 days after sending).
const tombstoneMs = 40 * 86400000;

const _damaged = SecureError('damaged', 'The secure messages on this phone cannot be opened. If the phone was restored from '
  'a backup, its key did not come along. Restore an Agora backup file, or start again with new keys.');

class Vault {
  Vault._(this.owner, this._file, this._db, this._key, this._state);

  final String owner;
  final File _file;
  final Database _db;
  final SecretKey _key;
  VaultState _state;
  Future<void> _queue = Future.value();
  bool _closed = false;

  VaultState get state => _state;
  bool get isClosed => _closed;

  /// This phone's key pair, read once.
  late final Future<OwnKey> me = OwnKey.read(_state.privateKey);

  static String keyName(String owner) => 'agora.securemsg.key.$owner';
  static File _fileOf(Directory dir, String owner) => File('${dir.path}/${sha256Hex(utf8Bytes(owner)).substring(0, 32)}.db');
  static bool exists(Directory dir, String owner) => _fileOf(dir, owner).existsSync();

  static Database _openDb(File f) {
    final db = sqlite3.open(f.path);
    // Deleted records are overwritten, and a change is on the disk before it counts as saved.
    db..execute('PRAGMA secure_delete = ON')..execute('PRAGMA synchronous = FULL')..execute('PRAGMA fullfsync = ON')
      ..execute('CREATE TABLE IF NOT EXISTS state(id INTEGER PRIMARY KEY CHECK (id = 1), box BLOB NOT NULL)')
      ..execute('CREATE TABLE IF NOT EXISTS msgs(id TEXT PRIMARY KEY, thread TEXT NOT NULL, seq INTEGER NOT NULL, exp INTEGER, box BLOB NOT NULL)')
      ..execute('CREATE INDEX IF NOT EXISTS msgs_thread ON msgs(thread, seq)')
      ..execute('CREATE TABLE IF NOT EXISTS seen(id TEXT PRIMARY KEY, at INTEGER NOT NULL)')
      ..execute('CREATE TABLE IF NOT EXISTS held(id TEXT PRIMARY KEY, box BLOB NOT NULL)');
    return db;
  }

  /// Makes a new archive, replacing any earlier one of this member. [fill] adds restored messages before it counts.
  static Future<Vault> create(Directory dir, TokenStore keys, VaultState state, {Future<void> Function(Vault v)? fill}) async {
    await erase(dir, keys, state.userId);
    final raw = randomBytes(32);
    Vault? v;
    try {
      await keys.write(keyName(state.userId), b64e(raw));
      if (await keys.read(keyName(state.userId)) != b64e(raw)) throw const FormatException();
      dir.createSync(recursive: true);
      final file = _fileOf(dir, state.userId);
      v = Vault._(state.userId, file, _openDb(file), SecretKey(raw), state);
      final box = await v._seal('state', state.toJson());
      v._db.execute('INSERT INTO state(id, box) VALUES (1, ?)', [box]);
      await fill?.call(v);
      return v;
    } on Object catch (e) {
      v?.close();
      await erase(dir, keys, state.userId);
      if (e is SecureError) rethrow;
      throw _storageError(e);
    }
  }

  /// Null when secure messages are not set up here.
  static Future<Vault?> open(Directory dir, TokenStore keys, String owner) async {
    if (!exists(dir, owner)) return null;
    final raw = await keys.read(keyName(owner));
    if (raw == null) throw _damaged;
    final file = _fileOf(dir, owner);
    Database? db;
    try {
      db = _openDb(file);
      final row = db.select('SELECT box FROM state WHERE id = 1').firstOrNull;
      if (row == null) throw _damaged;
      final key = SecretKey(b64d(raw));
      final state = VaultState.fromJson(await _open(key, owner, 'state', row['box'] as Uint8List));
      if (state.userId != owner) throw _damaged;
      return Vault._(owner, file, db, key, state);
    } on Object {
      db?.close();
      throw _damaged;
    }
  }

  /// Deletes the key first (which makes everything unreadable), then the files.
  static Future<void> erase(Directory dir, TokenStore keys, String owner) async {
    await keys.delete(keyName(owner));
    _delete(_fileOf(dir, owner));
  }

  /// Every member's archive on this phone (someone else signs in here).
  static Future<void> eraseAll(Directory dir, TokenStore keys) async {
    for (final k in await keys.keys()) {
      if (k.startsWith(keyName(''))) await keys.delete(k);
    }
    if (dir.existsSync()) dir.deleteSync(recursive: true);
  }

  static void _delete(File f) {
    for (final x in ['', '-journal', '-wal', '-shm']) {
      final part = File('${f.path}$x');
      if (part.existsSync()) part.deleteSync();
    }
  }

  void close() {
    if (_closed) return;
    _closed = true;
    _db.close();
  }

  // ---------------------------------------------------------------- sealing

  static final _aes = AesGcm.with256bits();

  /// JSON padded to a multiple of 256 bytes, bound to its place so records cannot be swapped around.
  Future<Uint8List> _seal(String place, Json value) async {
    final json = utf8Bytes(jsonEncode(value));
    final padded = Uint8List((json.length + 4 + 255) ~/ 256 * 256)..setAll(0, be(json.length, 4))..setAll(4, json);
    final box = await _aes.encrypt(padded, secretKey: _key, nonce: randomBytes(12), aad: utf8Bytes('$owner|$place'));
    return box.concatenation();
  }

  static Future<Json> _open(SecretKey key, String owner, String place, Uint8List box) async {
    final p = Uint8List.fromList(await _aes.decrypt(SecretBox.fromConcatenation(box, nonceLength: 12, macLength: 16),
      secretKey: key, aad: utf8Bytes('$owner|$place')));
    return obj(jsonDecode(utf8.decode(Uint8List.sublistView(p, 4, 4 + ByteData.sublistView(p).getUint32(0)))));
  }

  Future<String> _tag(String kind, String text) async => b64e((await Hmac.sha256()
    .calculateMac(utf8Bytes('$kind|$text'), secretKey: SecretKey(b64d(state.namesKey)))).bytes.sublist(0, 18));

  /// The storage key of a message: the same sender and message id always give the same key (that is the replay check).
  Future<String> messageKey(String fromUser, String id) => _tag('msg', jsonEncode([fromUser, id]));
  Future<String> _threadTag(String thread) => _tag('thread', thread);

  // ---------------------------------------------------------------- changes

  /// Applies a change to a copy of the state and stores it with its messages in one transaction. If anything fails,
  /// neither the disk nor [state] has changed. Changes run one after another.
  Future<void> commit(Changes Function(VaultState s) build) => _inTurn(() async {
    if (_closed) throw const SecureError('no_device', 'Secure messages were removed from this phone.');
    final before = jsonEncode(_state.toJson());
    final s = VaultState.fromJson(obj(jsonDecode(before)));
    final ch = build(s);
    if (ch.isEmpty && jsonEncode(s.toJson()) == before) return;
    final rows = <List<Object?>>[];
    for (final m in ch.put) {
      final id = await messageKey(m.fromUser, m.id);
      final old = _db.select('SELECT seq FROM msgs WHERE id = ?', [id]).firstOrNull;
      rows.add([id, await _threadTag(m.thread), old == null ? s.nextSeq++ : old['seq'], m.expiresAt, await _seal('msg|$id', m.toJson())]);
    }
    final held = [for (final h in ch.hold.entries) [h.key, await _seal('held|${h.key}', h.value.toJson())]];
    final box = await _seal('state', s.toJson());
    if (_closed) throw const SecureError('no_device', 'Secure messages were removed from this phone.');
    try {
      _db.execute('BEGIN IMMEDIATE');
      try {
        _db.execute('UPDATE state SET box = ? WHERE id = 1', [box]);
        for (final r in rows) {
          _db.execute('INSERT OR REPLACE INTO msgs(id, thread, seq, exp, box) VALUES (?, ?, ?, ?, ?)', r);
        }
        for (final k in ch.drop) {
          _db.execute('DELETE FROM msgs WHERE id = ?', [k]);
        }
        for (final x in ch.seen.entries) {
          _db.execute('INSERT OR REPLACE INTO seen(id, at) VALUES (?, ?)', [x.key, x.value]);
        }
        for (final h in held) {
          _db.execute('INSERT OR REPLACE INTO held(id, box) VALUES (?, ?)', h);
        }
        for (final k in ch.unhold) {
          _db.execute('DELETE FROM held WHERE id = ?', [k]);
        }
        _db.execute('COMMIT');
      } on Object {
        if (!_db.autocommit) _db.execute('ROLLBACK');
        rethrow;
      }
    } on SqliteException catch (e) {
      throw _storageError(e);
    }
    _state = s;
  });

  Future<T> _inTurn<T>(Future<T> Function() run) {
    final done = _queue.then((_) => run());
    _queue = done.then((_) {}, onError: (_) {});
    return done;
  }

  static SecureError _storageError(Object e) => e is SqliteException && e.resultCode == SqlError.SQLITE_FULL
    ? const SecureError('storage_full', 'There is no room left on this phone. Free some space and try again. Nothing was lost.')
    : const SecureError('storage_blocked', 'This phone could not store your secure messages. Try again.');

  // ---------------------------------------------------------------- reading

  bool hasSeen(String key) => _db.select('SELECT 1 FROM seen WHERE id = ?', [key]).isNotEmpty;

  Future<StoredMessage?> _load(Row r) async {
    try {
      final id = r['id'] as String;
      return StoredMessage.fromJson(await _open(_key, owner, 'msg|$id', r['box'] as Uint8List), key: id, seq: r['seq'] as int);
    } on SecretBoxAuthenticationError {
      return null; // one damaged record never hides the rest
    } on FormatException {
      return null;
    }
  }

  /// A page of a conversation, oldest first: the newest [limit] messages, or those just before [before] (a seq).
  Future<({List<StoredMessage> items, bool more})> page(String thread, int limit, {int? before}) async {
    final rows = _db.select('SELECT id, seq, box FROM msgs WHERE thread = ? AND seq < ? ORDER BY seq DESC LIMIT ?',
      [await _threadTag(thread), before ?? 1 << 62, limit + 1]);
    final now = DateTime.now().millisecondsSinceEpoch;
    final items = <StoredMessage>[];
    for (final r in rows.take(limit)) {
      final m = await _load(r);
      if (m != null && !(m.expiresAt != null && m.expiresAt! <= now)) items.add(m);
    }
    return (items: items.reversed.toList(), more: rows.length > limit);
  }

  Future<List<String>> threadKeys(String thread) async =>
    [for (final r in _db.select('SELECT id FROM msgs WHERE thread = ?', [await _threadTag(thread)])) r['id'] as String];

  /// Oldest first.
  Future<List<({String key, HeldItem item})>> heldItems() async {
    final out = <({String key, HeldItem item})>[];
    for (final r in _db.select('SELECT id, box FROM held')) {
      try {
        final id = r['id'] as String;
        out.add((key: id, item: HeldItem.fromJson(await _open(_key, owner, 'held|$id', r['box'] as Uint8List))));
      } on SecretBoxAuthenticationError { /* damaged: the others still show */ }
    }
    return out..sort((a, b) => a.item.at - b.item.at);
  }

  Future<List<StoredMessage>> allMessages() async => [for (final r in _db.select('SELECT id, seq, box FROM msgs ORDER BY seq')) ?await _load(r)];
  Map<String, int> allSeen() => {for (final r in _db.select('SELECT id, at FROM seen')) r['id'] as String: r['at'] as int};

  // ---------------------------------------------------------------- disappearing messages

  static int _purge(Database db, int now) {
    db.execute('DELETE FROM msgs WHERE exp IS NOT NULL AND exp <= ?', [now]);
    final n = db.updatedRows;
    db.execute('DELETE FROM seen WHERE at <= ?', [now - tombstoneMs]);
    return n;
  }

  /// Erases messages whose time is up. Returns how many.
  Future<int> purge(int now) => _inTurn(() async => _closed ? 0 : _purge(_db, now));

  /// The same for an archive that is not open; needs no key.
  static int purgeClosed(Directory dir, String owner, int now) {
    if (!exists(dir, owner)) return 0;
    final db = _openDb(_fileOf(dir, owner));
    try {
      return _purge(db, now);
    } finally {
      db.close();
    }
  }

  /// For tests: the bytes on the disk.
  Uint8List get rawFile => _file.readAsBytesSync();
}
