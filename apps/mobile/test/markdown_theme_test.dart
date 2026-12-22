import 'package:flutter/rendering.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:nova_ai/api.dart';
import 'package:nova_ai/chat.dart';
import 'package:nova_ai/theme.dart';

class FakeApi extends Api {
  @override
  Future<dynamic> call(
    String path, [
    String method = 'GET',
    Map<String, dynamic>? data,
  ]) async {
    if (path.startsWith('models?')) return [];
    if (path.contains('/messages')) {
      return [
        {'role': 'assistant', 'content': 'Readable reply', 'outcome': 'ok'},
      ];
    }
    return [
      {'id': 'chat', 'title': 'English title'},
    ];
  }
}

void main() {
  testWidgets(
    'Replies use NOVA colours in dark mode and keep their own direction',
    (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          locale: const Locale('ar'),
          supportedLocales: const [Locale('en'), Locale('ar')],
          localizationsDelegates: GlobalMaterialLocalizations.delegates,
          theme: novaTheme(Brightness.dark),
          home: ChatPage(api: FakeApi(), keys: const [], ar: true),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('فتح قائمة التنقل'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('English title').last);
      await tester.pumpAndSettle();
      // Selectable replies render through EditableText.
      final box = tester.allRenderObjects
          .whereType<RenderEditable>()
          .firstWhere((r) => r.text?.toPlainText() == 'Readable reply');
      final span = box.text!;
      Color? color;
      span.visitChildren((s) {
        color ??= s.style?.color;
        return color == null;
      });
      expect(color!.computeLuminance(), greaterThan(0.5));
      expect(box.textDirection, TextDirection.ltr);
    },
  );

  test('autoDirection follows the first strong letter', () {
    expect(
      autoDirection('ما هي عاصمة مصر؟', TextDirection.ltr),
      TextDirection.rtl,
    );
    expect(autoDirection('123 Hello', TextDirection.rtl), TextDirection.ltr);
    expect(autoDirection('123 …', TextDirection.rtl), TextDirection.rtl);
  });
}
