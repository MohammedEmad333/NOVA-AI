import 'dart:async';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:nova_ai/api.dart';
import 'package:nova_ai/chat.dart';
import 'package:nova_ai/main.dart';
import 'package:nova_ai/prefs.dart';

class FlakyApi extends Api {
  int conversationCalls = 0;
  Completer<List<dynamic>>? slowList;
  final keys = Completer<List<dynamic>>();
  List<dynamic> chats = [
    {'id': 'a', 'title': 'Keep me'},
    {'id': 'b', 'title': 'Delete me'},
  ];

  @override
  Future<dynamic> call(
    String path, [
    String method = 'GET',
    Map<String, dynamic>? data,
  ]) async {
    if (path == 'credentials') return keys.future;
    if (path.startsWith('models?')) return [];
    if (path.contains('/messages')) return [];
    if (method == 'DELETE') {
      chats = chats.where((c) => !path.endsWith(c['id'] as String)).toList();
      slowList = Completer();
      return null;
    }
    if (path.startsWith('conversations')) {
      conversationCalls++;
      if (conversationCalls == 1) throw const SocketException('stale');
      if (slowList != null) return slowList!.future;
      return chats;
    }
    return null;
  }
}

void main() {
  testWidgets('A later successful sync clears "Could not synchronize"', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        home: ChatPage(api: FlakyApi(), keys: const [], ar: false),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Could not synchronize'), findsOneWidget);
    for (final state in [
      AppLifecycleState.inactive,
      AppLifecycleState.hidden,
      AppLifecycleState.paused,
      AppLifecycleState.hidden,
      AppLifecycleState.inactive,
      AppLifecycleState.resumed,
    ]) {
      tester.binding.handleAppLifecycleStateChanged(state);
    }
    await tester.pumpAndSettle();
    expect(find.text('Could not synchronize'), findsNothing);
  });

  testWidgets('A deleted conversation leaves the list before the reload', (
    tester,
  ) async {
    final api = FlakyApi()..conversationCalls = 1;
    await tester.pumpWidget(
      MaterialApp(
        home: ChatPage(api: api, keys: const [], ar: false),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Open navigation menu'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Delete me'));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Delete conversation'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Delete'));
    await tester.pumpAndSettle(); // The reload is still pending (slowList).
    await tester.tap(find.byTooltip('Open navigation menu'));
    await tester.pumpAndSettle();
    expect(find.text('Delete me'), findsNothing);
    expect(find.text('Keep me'), findsOneWidget);
    api.slowList!.complete(api.chats);
    await tester.pumpAndSettle();
  });

  testWidgets('A remembered session opens chat while keys still load', (
    tester,
  ) async {
    final messenger =
        TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(
      const MethodChannel('nova/session'),
      (call) async => call.method == 'load' ? 'saved' : null,
    );
    final api = FlakyApi()..conversationCalls = 1;
    await tester.pumpWidget(
      NovaPrefs(
        ar: false,
        toggleLanguage: () {},
        toggleTheme: () {},
        child: MaterialApp(home: Home(api: api)),
      ),
    );
    await tester.pumpAndSettle();
    expect(api.keys.isCompleted, isFalse);
    expect(find.text('Start a conversation'), findsOneWidget);
    // No "add a key" prompt until we know there are no keys.
    expect(find.text('Add a provider key'), findsNothing);
    api.keys.complete([]);
    await tester.pumpAndSettle();
    expect(find.text('Add a provider key'), findsOneWidget);
  });
}
