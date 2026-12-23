import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:nova_ai/main.dart';

void main() {
  setUp(() {
    // No remembered session.
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(
          const MethodChannel('nova/session'),
          (call) async => null,
        );
    // No saved language or theme.
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(
          const MethodChannel('nova/prefs'),
          (call) async => null,
        );
  });

  testWidgets('Login opens in English and switches to Arabic RTL', (
    tester,
  ) async {
    await tester.pumpWidget(const Nova());
    await tester.pumpAndSettle();
    expect(find.text('Sign in'), findsOneWidget);
    await tester.tap(find.text('العربية'));
    await tester.pumpAndSettle();
    expect(find.text('دخول'), findsOneWidget);
    expect(
      Directionality.of(tester.element(find.byType(Scaffold))),
      TextDirection.rtl,
    );
  });

  testWidgets('Theme button switches between light and dark', (tester) async {
    await tester.pumpWidget(const Nova());
    await tester.pumpAndSettle();
    final before = Theme.of(tester.element(find.text('Sign in'))).brightness;
    await tester.tap(find.byTooltip('Change theme'));
    await tester.pumpAndSettle();
    expect(
      Theme.of(tester.element(find.text('Sign in'))).brightness,
      isNot(before),
    );
  });
}
