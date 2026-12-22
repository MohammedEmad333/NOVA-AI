import 'package:material_ui/material_ui.dart';

// Same palette as NOVA Web: neutral surfaces with a teal accent.
const _accentLight = Color(0xff0f766e);
const _accentDark = Color(0xff2dd4bf);
const logoStart = Color(0xff14b8a6);
const logoEnd = Color(0xff6366f1);

ThemeData novaTheme(Brightness brightness) {
  final dark = brightness == Brightness.dark;
  final scheme =
      ColorScheme.fromSeed(
        seedColor: dark ? _accentDark : _accentLight,
        brightness: brightness,
      ).copyWith(
        primary: dark ? _accentDark : _accentLight,
        onPrimary: dark ? const Color(0xff04201c) : Colors.white,
        primaryContainer: dark
            ? const Color(0xff10302c)
            : const Color(0xffdff2ef),
        onPrimaryContainer: dark
            ? const Color(0xff5eead4)
            : const Color(0xff0b5f58),
        surface: dark ? const Color(0xff0e1014) : const Color(0xfff7f8f9),
        onSurface: dark ? const Color(0xffe7eaee) : const Color(0xff15181d),
        onSurfaceVariant: dark
            ? const Color(0xff98a1ad)
            : const Color(0xff5b6470),
        surfaceContainerLowest: dark ? const Color(0xff121519) : Colors.white,
        surfaceContainerLow: dark ? const Color(0xff171a20) : Colors.white,
        surfaceContainer: dark
            ? const Color(0xff1a1e24)
            : const Color(0xfff0f3f4),
        surfaceContainerHigh: dark
            ? const Color(0xff1f242c)
            : const Color(0xffeceff2),
        outlineVariant: dark
            ? const Color(0xff262b33)
            : const Color(0xffe2e6ea),
        error: dark ? const Color(0xfff97066) : const Color(0xffb42318),
      );
  final shape = RoundedRectangleBorder(borderRadius: BorderRadius.circular(12));
  return ThemeData(
    colorScheme: scheme,
    brightness: brightness,
    scaffoldBackgroundColor: scheme.surface,
    appBarTheme: AppBarTheme(
      backgroundColor: scheme.surface,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      scrolledUnderElevation: 0,
      centerTitle: false,
      titleTextStyle: TextStyle(
        fontSize: 17,
        fontWeight: FontWeight.w600,
        color: scheme.onSurface,
      ),
    ),
    drawerTheme: DrawerThemeData(backgroundColor: scheme.surfaceContainer),
    cardTheme: CardThemeData(
      color: scheme.surfaceContainerLow,
      elevation: 0,
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: BorderSide(color: scheme.outlineVariant),
      ),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: scheme.surfaceContainerLow,
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(12)),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: BorderSide(color: scheme.outlineVariant),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(0, 48),
        shape: shape,
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: const Size(0, 44),
        shape: shape,
        side: BorderSide(color: scheme.outlineVariant),
      ),
    ),
    chipTheme: ChipThemeData(
      side: BorderSide.none,
      shape: const StadiumBorder(),
      labelStyle: const TextStyle(fontSize: 12),
    ),
  );
}

/// The NOVA mark: a four-point star on a teal-to-indigo rounded square.
class NovaLogo extends StatelessWidget {
  final double size;
  const NovaLogo({super.key, this.size = 28});
  @override
  Widget build(BuildContext context) => Container(
    width: size,
    height: size,
    decoration: BoxDecoration(
      borderRadius: BorderRadius.circular(size * 0.28),
      gradient: const LinearGradient(
        begin: Alignment.topLeft,
        end: Alignment.bottomRight,
        colors: [logoStart, logoEnd],
      ),
    ),
    child: Icon(Icons.auto_awesome, color: Colors.white, size: size * 0.6),
  );
}

/// A small rounded status label used on key cards.
class StatusBadge extends StatelessWidget {
  final String text;
  final bool good;
  final bool warn;
  const StatusBadge(
    this.text, {
    super.key,
    this.good = false,
    this.warn = false,
  });
  @override
  Widget build(BuildContext context) {
    final dark = Theme.of(context).brightness == Brightness.dark;
    final (bg, fg) = good
        ? (
            dark ? const Color(0xff12301f) : const Color(0xffdcfce7),
            dark ? const Color(0xff86efac) : const Color(0xff166534),
          )
        : warn
        ? (
            dark ? const Color(0xff3a2414) : const Color(0xffffedd5),
            dark ? const Color(0xfffdba74) : const Color(0xff9a3412),
          )
        : (
            Theme.of(context).colorScheme.surfaceContainerHigh,
            Theme.of(context).colorScheme.onSurfaceVariant,
          );
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 3),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(999),
      ),
      child: Text(text, style: TextStyle(fontSize: 12, color: fg)),
    );
  }
}
