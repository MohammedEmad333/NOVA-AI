import 'package:material_ui/material_ui.dart';

/// App-wide language and theme, available to every route below MaterialApp.
class NovaPrefs extends InheritedWidget {
  final bool ar;
  final VoidCallback toggleLanguage;
  final VoidCallback toggleTheme;
  const NovaPrefs({
    super.key,
    required this.ar,
    required this.toggleLanguage,
    required this.toggleTheme,
    required super.child,
  });

  static NovaPrefs? maybeOf(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<NovaPrefs>();

  static NovaPrefs of(BuildContext context) => maybeOf(context)!;

  @override
  bool updateShouldNotify(NovaPrefs old) => old.ar != ar;
}
