import 'package:flutter/services.dart';

/// The signed-in token, kept across restarts by MainActivity, encrypted with
/// a key held in the Android Keystore. Failures (or tests, where the channel
/// is missing) just mean "not remembered": the user signs in again.
class SessionStore {
  static const _channel = MethodChannel('nova/session');

  static Future<String?> load() async {
    try {
      // The answer comes from the phone itself, but a cold start while the
      // phone is locked or busy can take seconds (2 s once signed a user out).
      // The limit only guards against a hang; the splash shows meanwhile.
      return await _channel
          .invokeMethod<String>('load')
          .timeout(const Duration(seconds: 15));
    } catch (_) {
      return null;
    }
  }

  static Future<void> save(String token) async {
    try {
      await _channel.invokeMethod<void>('save', {'token': token});
    } catch (_) {}
  }

  static Future<void> clear() async {
    try {
      await _channel.invokeMethod<void>('clear');
    } catch (_) {}
  }
}

/// Language ('en' or 'ar') and theme ('system', 'light' or 'dark'), kept
/// between launches. Missing or unreadable values fall back to defaults.
class PrefsStore {
  static const _channel = MethodChannel('nova/prefs');

  static Future<({String? language, String? theme})> load() async {
    try {
      final map = await _channel
          .invokeMapMethod<String, String?>('load')
          .timeout(const Duration(seconds: 2));
      return (language: map?['language'], theme: map?['theme']);
    } catch (_) {
      return (language: null, theme: null);
    }
  }

  static Future<void> save(String language, String theme) async {
    try {
      await _channel.invokeMethod<void>('save', {
        'language': language,
        'theme': theme,
      });
    } catch (_) {}
  }
}
