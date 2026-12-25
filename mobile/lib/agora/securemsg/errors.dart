/// Turns anything that can go wrong into a sentence a member can act on. Library and server internals never show.
library;

import 'dart:async' show TimeoutException;
import 'dart:io' show HttpException, SocketException;

import 'package:http/http.dart' show ClientException;

import '../api/json_http.dart';
import 'base.dart';

const _text = <String, (String, String)>{
  'key_in_use': ('bad_key', 'This key already belongs to another member. Make a new key instead.'),
  'key_removed': ('key_removed', 'This key was removed from your account earlier, so it cannot be used again. Make a new key instead.'),
  'key_expired': ('key_expired', 'This key has ended or ends within a week. Make a new key instead.'),
  'key_has_identity': ('bad_key', 'Agora could not accept this key. Make a new key instead.'),
  'weak_key': ('bad_key', 'This key is not strong enough. Make a new key instead.'),
  'bad_key': ('bad_key', 'Agora could not accept this key. Make a new key instead.'),
  'too_many_devices': ('bad_key', 'You already have the most devices allowed. Remove one you no longer use first.'),
  'bad_challenge': ('server', 'This took too long. Try again.'),
  'bad_proof': ('server', 'Agora could not confirm that this key is yours. Try again.'),
  'device_pending': ('device_pending', 'This phone is waiting for your approval from another device.'),
  'group_needed': ('group_changed', 'A conversation with more than one person needs a group. Start a group instead.'),
  'not_in_group': ('group_changed', 'You are not in this group any more.'),
  'group_full': ('group_changed', 'This group is full.'),
  'not_allowed': ('not_reachable', 'You can only write to your connections and people in your groups.'),
  'mailbox_full': ('server', 'Their mailbox is full. They need to open Secure messages before they can get more.'),
  'slow_down': ('server', 'You are doing this very often. Wait a few minutes and try again.'),
  'recovery_wait': ('recovery_wait', 'The waiting time is not over yet.'),
  'suite_off': ('server', 'This kind of encryption is switched off here.'),
  'message_id_used': ('server', 'This message could not be sent. Write it again.'),
  'bad_message': ('server', 'Agora did not accept this message. Try again.'),
  'unknown_device': ('server', "Someone's devices changed while this was being sent. Try again."),
};

bool _offline(Object e) => e is SocketException || e is ClientException || e is HttpException || e is TimeoutException;

SecureError toSecureError(Object e) {
  if (e is SecureError) return e;
  if (_offline(e)) return const SecureError('offline', 'Could not reach Agora. Check your connection and try again.');
  if (e is BadMessage || e is PgpError) return const SecureError('damaged', 'This could not be decrypted or checked.');
  if (e is! AgoraApiException) return const SecureError('server', 'Something went wrong. Try again.');
  if (_text[e.code] case (final String code, final String message)) return SecureError(code, message);
  return switch (e.statusCode) {
    404 when e.message.toLowerCase().contains('device not found') =>
      const SecureError('device_removed', 'This phone is no longer on your account. Messages already here can still be read.'),
    404 => const SecureError('server', 'Agora could not find that. It may have changed; go back and try again.'),
    401 => const SecureError('server', 'Your session has ended. Sign in again.'),
    429 => const SecureError('server', 'Too many tries. Wait a moment and try again.'),
    >= 500 => const SecureError('server', 'Agora had a problem on its side. Try again in a moment.'),
    _ => const SecureError('server', 'Something went wrong. Try again.'),
  };
}

String secureProblem(Object e) => toSecureError(e).message;

/// Worth trying again later with nothing changed: the network, or the server's side.
bool isTemporary(Object e) =>
  _offline(e) || (e is AgoraApiException && (e.statusCode == 401 || e.statusCode == 429 || e.statusCode >= 500));
