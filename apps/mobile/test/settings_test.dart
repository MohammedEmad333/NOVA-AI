import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:nova_ai/api.dart';
import 'package:nova_ai/prefs.dart';
import 'package:nova_ai/settings.dart';

class FakeApi extends Api {
  final calls = <String>[];
  List<dynamic> eligible = ['glm-4.7-flash', 'glm-4.5-flash'];
  List<dynamic> keys = [
    {
      'id': 'k',
      'provider': 'zai',
      'label': 'Personal',
      'available': true,
      'billing_status': '',
      'last_verified': null,
    },
  ];
  @override
  Future<dynamic> call(
    String path, [
    String method = 'GET',
    Map<String, dynamic>? data,
  ]) async {
    calls.add(
      '$method $path${data?['model'] != null ? ' ${data!['model']}' : ''}',
    );
    if (path == 'credentials' && method == 'POST') {
      keys = [
        ...keys,
        {
          'id': 'new',
          'provider': 'zai',
          'label': data!['label'],
          'available': true,
        },
      ];
      return {'id': 'new'};
    }
    if (path == 'credentials') return keys;
    if (path == 'providers')
      return [
        {'id': 'zai', 'free_policy': 'free_model_price'},
      ];
    if (path.endsWith('/test')) {
      return {
        'models': ['glm-4.7-flash', 'glm-4.5-flash', 'glm-5'],
        'verifiable_models': eligible,
        'billing_status': '',
      };
    }
    if (path.endsWith('/verify-model')) return {'ok': true};
    return null;
  }
}

Widget host(Api api) => NovaPrefs(
  ar: false,
  toggleLanguage: () {},
  toggleTheme: () {},
  child: MaterialApp(home: SettingsPage(api: api)),
);

void main() {
  testWidgets('Test lists models and Verify all checks each eligible one', (
    tester,
  ) async {
    final api = FakeApi();
    await tester.pumpWidget(host(api));
    await tester.pumpAndSettle();
    expect(find.text('Personal'), findsOneWidget);
    expect(find.text('Z.ai (GLM)'), findsWidgets);
    await tester.tap(find.text('Test'));
    await tester.pumpAndSettle();
    expect(find.text('Models returned 3'), findsOneWidget);
    await tester.ensureVisible(find.text('Verify all (2)'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Verify all (2)'));
    await tester.pumpAndSettle();
    expect(
      api.calls,
      containsAll([
        'POST credentials/k/verify-model glm-4.7-flash',
        'POST credentials/k/verify-model glm-4.5-flash',
      ]),
    );
    expect(find.text('Verified 2 of 2 models'), findsOneWidget);
  });

  testWidgets('Saving a new key tests it and verifies its models', (
    tester,
  ) async {
    final api = FakeApi();
    await tester.pumpWidget(host(api));
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'Label'), 'Work');
    await tester.enterText(
      find.widgetWithText(
        TextField,
        'New API key (Cloudflare: account ID:token)',
      ),
      'secret',
    );
    await tester.ensureVisible(find.text('Save key'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Save key'));
    await tester.pumpAndSettle();
    expect(
      api.calls,
      containsAllInOrder([
        'POST credentials',
        'POST credentials/new/test',
        'POST credentials/new/verify-model glm-4.7-flash',
      ]),
    );
    expect(find.text('Verified 2 of 2 models'), findsOneWidget);
  });

  testWidgets('Test explains when no model can be verified', (tester) async {
    final api = FakeApi()..eligible = [];
    await tester.pumpWidget(host(api));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Test'));
    await tester.pumpAndSettle();
    expect(
      find.text(
        'Models returned 3 · none of them can be verified as free with this key',
      ),
      findsOneWidget,
    );
    expect(find.textContaining('Verify'), findsNothing);
  });
}
