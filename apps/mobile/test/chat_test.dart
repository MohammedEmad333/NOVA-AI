import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:nova_ai/api.dart';
import 'package:nova_ai/chat.dart';

class FakeApi extends Api {
  @override
  Future<dynamic> call(
    String path, [
    String method = 'GET',
    Map<String, dynamic>? data,
  ]) async {
    if (path.startsWith('models?'))
      return [
        {'id': 'm', 'remote_id': 'nvidia/nemotron-3.5-lightning:free', 'pricing': 'free'},
      ];
    if (path.contains('/messages'))
      return [
        {'role': 'assistant', 'content': 'Saved **reply**', 'outcome': 'ok', 'provider': 'openrouter', 'model': 'nvidia/nemotron-3.5-lightning:free'},
      ];
    return [
      {'id': 'chat', 'title': 'Yesterday'},
    ];
  }
}

void main() {
  testWidgets('Verified model selector and saved conversations', (
    tester,
  ) async {
    await tester.pumpWidget(
      MaterialApp(
        home: ChatPage(
          api: FakeApi(),
          keys: const [
            {'id': 'k', 'provider': 'openrouter', 'label': 'Personal'},
          ],
          ar: false,
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Automatic free failover'), findsOneWidget);
    await tester.tap(find.byType(DropdownButton<bool>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Choose a free model').last);
    await tester.pumpAndSettle();
    expect(find.text('nvidia/nemotron-3.5-lightning:free · free'), findsOneWidget);
    await tester.tap(find.byTooltip('Open navigation menu'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Yesterday'));
    await tester.pumpAndSettle();
    expect(find.text('NOVA'), findsOneWidget);
    expect(find.text('openrouter · nvidia/nemotron-3.5-lightning:free'), findsOneWidget);
  });
}
