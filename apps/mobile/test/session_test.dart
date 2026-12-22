import 'dart:io';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:nova_ai/api.dart';
import 'package:nova_ai/main.dart';
import 'package:nova_ai/prefs.dart';

class FakeApi extends Api {
  bool reject = false;
  @override
  Future<dynamic> call(
    String path, [
    String method = 'GET',
    Map<String, dynamic>? data,
  ]) async {
    if (reject) {
      token = null; // What the real client does on 401.
      throw const HttpException('login_required');
    }
    if (path == 'mobile/sessions') return {'token': 'fresh'};
    return [];
  }
}

const channel = MethodChannel('nova/session');

void main() {
  late List<String> calls;
  String? stored;

  setUp(() {
    calls = [];
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(channel, (call) async {
          calls.add(call.method);
          if (call.method == 'load') return stored;
          if (call.method == 'save') stored = call.arguments['token'] as String;
          if (call.method == 'clear') stored = null;
          return null;
        });
  });

  Widget app(Api api) => NovaPrefs(
    ar: false,
    toggleLanguage: () {},
    toggleTheme: () {},
    child: MaterialApp(home: Home(api: api)),
  );

  testWidgets('A remembered session opens straight into chat', (tester) async {
    stored = 'saved';
    final api = FakeApi();
    await tester.pumpWidget(app(api));
    await tester.pumpAndSettle();
    expect(api.token, 'saved');
    expect(find.text('Start a conversation'), findsOneWidget);
    expect(find.text('Sign in'), findsNothing);
  });

  testWidgets('A rejected session is forgotten and shows sign-in', (
    tester,
  ) async {
    stored = 'expired';
    await tester.pumpWidget(app(FakeApi()..reject = true));
    await tester.pumpAndSettle();
    expect(find.text('Sign in'), findsOneWidget);
    expect(stored, isNull);
  });

  testWidgets('Signing in remembers the token', (tester) async {
    stored = null;
    await tester.pumpWidget(app(FakeApi()));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Sign in'));
    await tester.pumpAndSettle();
    expect(stored, 'fresh');
    expect(calls, containsAllInOrder(['load', 'save']));
  });
}
