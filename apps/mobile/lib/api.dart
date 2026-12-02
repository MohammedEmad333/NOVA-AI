import 'dart:convert';
import 'dart:io';

class Api {
  final String origin;
  String? token;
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
    final client = HttpClient()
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
        throw HttpException('Request failed (${res.statusCode})');
      }
      return body.isEmpty ? null : jsonDecode(body);
    } finally {
      client.close(force: true);
    }
  }
}
