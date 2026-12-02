// Standalone TLS loopback contract check. Trust only the disposable test certificate.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import '../lib/api.dart';

void require(bool condition, String message) {
  if (!condition) throw StateError(message);
}

Future<void> main() async {
  final tmp = await Directory.systemTemp.createTemp('nova-wire-');
  final cert = '${tmp.path}/cert', key = '${tmp.path}/key';
  try {
    final result = await Process.run('openssl', [
      'req',
      '-x509',
      '-newkey',
      'rsa:2048',
      '-nodes',
      '-days',
      '1',
      '-subj',
      '/CN=localhost',
      '-addext',
      'subjectAltName=IP:127.0.0.1',
      '-keyout',
      key,
      '-out',
      cert,
    ]);
    require(result.exitCode == 0, 'test certificate');
    final tls = SecurityContext()
      ..useCertificateChain(cert)
      ..usePrivateKey(key);
    final server = await HttpServer.bindSecure(
      InternetAddress.loopbackIPv4,
      0,
      tls,
    );
    final release = Completer<void>();
    server.listen((r) async {
      if (r.uri.path.endsWith('/sessions')) {
        r.response.write(jsonEncode({'token': 'local-session'}));
      } else if (r.headers.value('Authorization') != 'Bearer local-session' ||
          r.headers.value('X-Nova-Request') != '1') {
        r.response.statusCode = 401;
      } else if (r.uri.queryParameters['stream'] == 'true') {
        r.response.bufferOutput = false;
        r.response.headers.contentType = ContentType('text', 'event-stream');
        r.response.write('event: delta\ndata: {"text":"part"}\n\n');
        await r.response.flush();
        await release.future.timeout(const Duration(seconds: 5));
        r.response.write('event: done\ndata: {}\n\n');
      } else {
        r.response.statusCode = 401;
      }
      await r.response.close();
    });
    try {
      final trust = SecurityContext()..setTrustedCertificates(cert);
      await HttpOverrides.runZoned(
        () async {
          final api = Api(origin: 'https://127.0.0.1:${server.port}');
          api.token = (await api.call('mobile/sessions', 'POST', {}))['token'];
          final parts = <String>[];
          await for (final text in ChatStream().receive(api, 'test', {})) {
            parts.add(text);
            release.complete();
          }
          require(parts.join() == 'part', 'incremental response');
          try {
            await api.call('usage');
          } on HttpException {
            require(api.token == null, 'revoked session cleared');
          }
        },
        createHttpClient: (_) => HttpOverrides.current == null
            ? HttpClient(context: trust)
            : makeClient(trust),
      );
    } finally {
      await server.close(force: true);
    }
  } finally {
    await tmp.delete(recursive: true);
  }
}

HttpClient makeClient(SecurityContext context) =>
    _ClientFactory().createHttpClient(context);

class _ClientFactory extends HttpOverrides {}
