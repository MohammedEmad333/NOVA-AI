import 'dart:convert';
import 'dart:io';

class Api {
  final String origin;
  String? _token;
  HttpClient? _client;

  /// Called when the token changes (sign-in, sign-out, or a 401 clearing it).
  void Function(String? token)? onToken;
  String? get token => _token;
  set token(String? value) {
    if (value == _token) return;
    _token = value;
    onToken?.call(value);
  }

  Api({
    this.origin = const String.fromEnvironment(
      'NOVA_ORIGIN',
      defaultValue: 'https://nova-ai.edubridge.win',
    ),
  });
  Future<dynamic> call(
    String path, [
    String method = 'GET',
    Map<String, dynamic>? data,
  ]) async {
    final uri = Uri.parse('$origin/api/$path');
    if (uri.scheme != 'https') throw StateError('HTTPS required');
    try {
      return await _send(method, uri, data);
    } on ApiException {
      rethrow;
    } catch (_) {
      // A kept-alive connection can go stale while Android freezes the app in
      // the background. Reads are safe to repeat once on a fresh connection.
      if (method != 'GET') rethrow;
      return _send(method, uri, data);
    }
  }

  Future<dynamic> _send(
    String method,
    Uri uri,
    Map<String, dynamic>? data,
  ) async {
    // One shared client keeps the TLS connection alive between requests;
    // a new handshake per call made opening a conversation take seconds.
    final client = _client ??= HttpClient()
      ..connectionTimeout = const Duration(seconds: 10);
    try {
      final req = await client.openUrl(method, uri);
      req.followRedirects = false;
      req.headers.set('X-Nova-Request', '1');
      if (token != null)
        req.headers.set(HttpHeaders.authorizationHeader, 'Bearer $token');
      if (data != null) {
        req.headers.contentType = ContentType.json;
        req.write(jsonEncode(data));
      }
      final res = await req.close().timeout(const Duration(seconds: 45));
      final body = await utf8.decoder
          .bind(res)
          .join()
          .timeout(const Duration(seconds: 10));
      if (res.statusCode >= 300) {
        if (res.statusCode == 401) token = null;
        throw ApiException(errorDetail(body, res.statusCode));
      }
      return body.isEmpty ? null : jsonDecode(body);
    } on ApiException {
      rethrow; // An error reply; the connection itself is fine.
    } catch (_) {
      // Anything else (including dart:io's HttpException for a connection
      // closed mid-request) means the connection is unusable: drop it.
      if (identical(_client, client)) _client = null;
      client.close(force: true);
      rethrow;
    }
  }
}

/// An error reply from the API, carrying its `detail` code. Kept distinct from
/// dart:io's own HttpException, which also reports broken connections.
class ApiException extends HttpException {
  const ApiException(super.message);
}

String errorDetail(String body, int status) {
  try {
    final detail = jsonDecode(body)['detail'];
    if (detail is String && RegExp(r'^[a-z_]{1,80}$').hasMatch(detail)) {
      return detail;
    }
  } catch (_) {
    return 'request_failed';
  }
  return status == 401 ? 'login_required' : 'request_failed';
}

class ChatStream {
  HttpClient? _client;
  int fallbackAttempts = 0;
  bool stopped = false;
  void stop() {
    stopped = true;
    _client?.close(force: true);
  }

  Stream<String> receive(Api api, String id, Map<String, dynamic> data) async* {
    final uri = Uri.parse(
      '${api.origin}/api/conversations/$id/messages?stream=true',
    );
    if (uri.scheme != 'https') throw StateError('HTTPS required');
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 8);
    _client = client;
    try {
      final req = await client.postUrl(uri);
      req.followRedirects = false;
      req.headers.contentType = ContentType.json;
      req.headers.set('Authorization', 'Bearer ${api.token}');
      req.headers.set('X-Nova-Request', '1');
      req.write(jsonEncode(data));
      final res = await req.close().timeout(const Duration(seconds: 35));
      if (res.statusCode == 401) api.token = null;
      if (res.statusCode != 200) {
        final body = await utf8.decoder
            .bind(res)
            .join()
            .timeout(const Duration(seconds: 10));
        throw ApiException(errorDetail(body, res.statusCode));
      }
      String event = '';
      bool done = false;
      await for (final line
          in res
              .transform(utf8.decoder)
              .transform(const LineSplitter())
              .timeout(const Duration(seconds: 300))) {
        if (line.startsWith('event: ')) event = line.substring(7);
        if (!line.startsWith('data: ')) continue;
        final frame = jsonDecode(line.substring(6));
        if (event == 'delta') yield frame['text'] as String;
        if (event == 'done') {
          done = true;
          fallbackAttempts = frame['fallback_attempts'] as int? ?? 0;
        }
        if (event == 'error')
          throw ApiException(errorDetail(jsonEncode(frame), 502));
      }
      if (!done) throw const HttpException('Incomplete stream');
    } finally {
      client.close(force: true);
    }
  }
}
