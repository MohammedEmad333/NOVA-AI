import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:nova_ai/main.dart';

void main() {
  testWidgets('Login opens in English and switches to Arabic RTL', (
    tester,
  ) async {
    await tester.pumpWidget(const Nova());
    expect(find.text('Sign in'), findsOneWidget);
    await tester.tap(find.text('العربية'));
    await tester.pumpAndSettle();
    expect(find.text('دخول'), findsOneWidget);
    expect(
      Directionality.of(tester.element(find.byType(Scaffold))),
      TextDirection.rtl,
    );
  });
}
