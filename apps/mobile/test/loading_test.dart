import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:nova_ai/api.dart';
import 'package:nova_ai/chat.dart';

class SlowApi extends Api {
  final history = Completer<List<dynamic>>();
  @override
  Future<dynamic> call(
    String path, [
    String method = 'GET',
    Map<String, dynamic>? data,
  ]) async {
    if (path.startsWith('models?')) return [];
    if (path.contains('/messages')) return history.future;
    return [
      {'id': 'chat', 'title': 'Older chat'},
    ];
  }
}

void main() {
  testWidgets('Opening a conversation shows a spinner, not the empty state', (
    tester,
  ) async {
    final api = SlowApi();
    await tester.pumpWidget(
      MaterialApp(
        home: ChatPage(api: api, keys: const [], ar: false),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Start a conversation'), findsOneWidget);
    await tester.tap(find.byTooltip('Open navigation menu'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Older chat'));
    await tester.pump(const Duration(milliseconds: 500));
    expect(find.byType(CircularProgressIndicator), findsOneWidget);
    expect(find.text('Start a conversation'), findsNothing);
    api.history.complete([
      {'role': 'assistant', 'content': 'Loaded', 'outcome': 'ok'},
    ]);
    await tester.pumpAndSettle();
    expect(find.byType(CircularProgressIndicator), findsNothing);
    expect(find.text('Loaded'), findsOneWidget);
  });
}
