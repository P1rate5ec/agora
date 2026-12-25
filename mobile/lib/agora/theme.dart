import 'package:material_ui/material_ui.dart';

/// Agora Dusk palette. Source of truth: infra/branding/tokens.json
/// (keep in sync; test/agora/theme_test.dart checks contrast).
class AgoraPalette {
  const AgoraPalette({
    required this.bg, required this.surface, required this.surface2,
    required this.border, required this.borderStrong,
    required this.text, required this.muted,
    required this.primary, required this.primaryStrong, required this.onPrimary,
    required this.pink, required this.magenta, required this.orange, required this.green,
    required this.danger, required this.warning, required this.focus,
    required this.onAccent,
  });

  final Color bg, surface, surface2, border, borderStrong, text, muted;
  final Color primary, primaryStrong, onPrimary;
  final Color pink, magenta, orange, green, danger, warning, focus, onAccent;

  static const dark = AgoraPalette(
    bg: Color(0xFF15111E), surface: Color(0xFF1D1729), surface2: Color(0xFF282036),
    border: Color(0xFF3D3352), borderStrong: Color(0xFF7D6D9C),
    text: Color(0xFFEBE4F7), muted: Color(0xFFBDB2D6),
    primary: Color(0xFFBB9AF7), primaryStrong: Color(0xFFD4BCFF), onPrimary: Color(0xFF1A1326),
    pink: Color(0xFFF479B8), magenta: Color(0xFFD870E8),
    orange: Color(0xFFFF9E64), green: Color(0xFF9ECE6A),
    danger: Color(0xFFFF7A93), warning: Color(0xFFE0AF68),
    focus: Color(0xFF9ECE6A), onAccent: Color(0xFF1A1326));

  static const light = AgoraPalette(
    bg: Color(0xFFFAF7FD), surface: Color(0xFFFFFFFF), surface2: Color(0xFFF2ECFA),
    border: Color(0xFFDDD2EE), borderStrong: Color(0xFF8C7FA6),
    text: Color(0xFF1F1730), muted: Color(0xFF5F5475),
    primary: Color(0xFF6B3FC6), primaryStrong: Color(0xFF55309F), onPrimary: Color(0xFFFFFFFF),
    pink: Color(0xFFB02A73), magenta: Color(0xFF9B2AA8),
    orange: Color(0xFFA84A0C), green: Color(0xFF3B7A1E),
    danger: Color(0xFFB3261E), warning: Color(0xFF8A5A00),
    focus: Color(0xFF6B3FC6), onAccent: Color(0xFFFFFFFF));

  /// Ink on black: the web's third theme (globals.css, data-theme="sumi"). A look the member picks, never the default.
  static const sumi = AgoraPalette(
    bg: Color(0xFF000000), surface: Color(0xFF000000), surface2: Color(0xFF0A0A0A),
    border: Color(0xFF3A3632), borderStrong: Color(0xFF8A837B),
    text: Color(0xFFCDC4BA), muted: Color(0xFFB0A9A0),
    primary: Color(0xFFCDC4BA), primaryStrong: Color(0xFFE2DBD2), onPrimary: Color(0xFF000000),
    pink: Color(0xFFD98AA8), magenta: Color(0xFFC99AD6),
    orange: Color(0xFFE07040), green: Color(0xFF8FBF8A),
    danger: Color(0xFFEF8A7A), warning: Color(0xFFD9B26A),
    focus: Color(0xFF8FBF8A), onAccent: Color(0xFF000000));

  static AgoraPalette of(Brightness b) => b == Brightness.dark ? dark : light;
}

/// Accent colours for Agora screens: `Theme.of(context).extension<AgoraColors>()!`.
@immutable
class AgoraColors extends ThemeExtension<AgoraColors> {
  const AgoraColors({
    required this.pink, required this.magenta, required this.orange,
    required this.green, required this.warning, required this.primaryStrong,
    required this.onAccent,
  });

  factory AgoraColors.fromPalette(AgoraPalette p) => AgoraColors(
    pink: p.pink, magenta: p.magenta, orange: p.orange, green: p.green,
    warning: p.warning, primaryStrong: p.primaryStrong, onAccent: p.onAccent);

  final Color pink, magenta, orange, green, warning, primaryStrong, onAccent;

  @override
  AgoraColors copyWith({Color? pink, Color? magenta, Color? orange, Color? green,
      Color? warning, Color? primaryStrong, Color? onAccent}) =>
    AgoraColors(
      pink: pink ?? this.pink, magenta: magenta ?? this.magenta,
      orange: orange ?? this.orange, green: green ?? this.green,
      warning: warning ?? this.warning,
      primaryStrong: primaryStrong ?? this.primaryStrong,
      onAccent: onAccent ?? this.onAccent);

  @override
  AgoraColors lerp(ThemeExtension<AgoraColors>? other, double t) {
    if (other is! AgoraColors) return this;
    return AgoraColors(
      pink: Color.lerp(pink, other.pink, t)!,
      magenta: Color.lerp(magenta, other.magenta, t)!,
      orange: Color.lerp(orange, other.orange, t)!,
      green: Color.lerp(green, other.green, t)!,
      warning: Color.lerp(warning, other.warning, t)!,
      primaryStrong: Color.lerp(primaryStrong, other.primaryStrong, t)!,
      onAccent: Color.lerp(onAccent, other.onAccent, t)!);
  }
}

/// "Agora Dusk" theme. Store identifiers and launcher icons are deliberately
/// untouched (UPSTREAM.md).
abstract final class AgoraBrand {
  static const name = 'Agora';
  static const fontFamily = 'JetBrains Mono';
  static const fontFallback = ['ui-monospace', 'SFMono-Regular', 'Menlo', 'Consolas', 'monospace'];
  static const radiusSm = 6.0;
  static const radiusMd = 10.0;
  static const radiusLg = 14.0;
  static const readingSize = 16.0;

  /// Kept for older call sites.
  static const primary = Color(0xFFBB9AF7);
  static const accent = Color(0xFFFF9E64);

  static ColorScheme colorScheme(Brightness b, [AgoraPalette? palette]) {
    final p = palette ?? AgoraPalette.of(b);
    return ColorScheme(
      brightness: b,
      primary: p.primary, onPrimary: p.onPrimary,
      primaryContainer: p.primaryStrong, onPrimaryContainer: p.onPrimary,
      secondary: p.pink, onSecondary: p.onAccent,
      secondaryContainer: p.surface2, onSecondaryContainer: p.text,
      tertiary: p.orange, onTertiary: p.onAccent,
      tertiaryContainer: p.surface2, onTertiaryContainer: p.text,
      error: p.danger, onError: p.onAccent,
      surface: p.surface, onSurface: p.text, onSurfaceVariant: p.muted,
      surfaceDim: p.bg, surfaceBright: p.surface2,
      surfaceContainerLowest: p.bg, surfaceContainerLow: p.surface,
      surfaceContainer: p.surface, surfaceContainerHigh: p.surface2,
      surfaceContainerHighest: p.surface2,
      outline: p.borderStrong, outlineVariant: p.border,
      shadow: const Color(0xFF000000), scrim: const Color(0xFF000000),
      inverseSurface: p.text, onInverseSurface: p.bg, inversePrimary: p.primaryStrong,
      surfaceTint: p.primary);
  }

  static ThemeData theme(Brightness b, [AgoraPalette? palette]) {
    final p = palette ?? AgoraPalette.of(b);
    final scheme = colorScheme(b, p);
    final sm = RoundedRectangleBorder(borderRadius: BorderRadius.circular(radiusSm));
    final md = BorderRadius.circular(radiusMd);
    OutlineInputBorder inputBorder(Color c, [double w = 1]) => OutlineInputBorder(
      borderRadius: BorderRadius.circular(radiusSm), borderSide: BorderSide(color: c, width: w));

    final base = ThemeData(
      useMaterial3: true,
      brightness: b,
      colorScheme: scheme,
      fontFamily: fontFamily,
      fontFamilyFallback: fontFallback,
      scaffoldBackgroundColor: p.bg,
      canvasColor: p.bg,
      dividerColor: p.border,
      focusColor: p.focus,
    );
    // Text a member reads is never under 16 px; the phone's text size setting scales it from there.
    TextStyle? read(TextStyle? s) => s?.copyWith(fontSize: readingSize);
    final text = base.textTheme.copyWith(
      bodySmall: read(base.textTheme.bodySmall), bodyMedium: read(base.textTheme.bodyMedium),
      bodyLarge: read(base.textTheme.bodyLarge), titleSmall: read(base.textTheme.titleSmall),
      labelSmall: read(base.textTheme.labelSmall), labelMedium: read(base.textTheme.labelMedium));
    return base.copyWith(
      textTheme: text,
      extensions: [AgoraColors.fromPalette(p)],
      dividerTheme: DividerThemeData(color: p.border, thickness: 1, space: 1),
      appBarTheme: AppBarTheme(
        backgroundColor: p.bg, foregroundColor: p.text, surfaceTintColor: Colors.transparent,
        elevation: 0, scrolledUnderElevation: 0),
      filledButtonTheme: FilledButtonThemeData(style: FilledButton.styleFrom(
        backgroundColor: p.primary, foregroundColor: p.onPrimary, shape: sm)),
      elevatedButtonTheme: ElevatedButtonThemeData(style: ElevatedButton.styleFrom(
        backgroundColor: p.primary, foregroundColor: p.onPrimary, shape: sm, elevation: 0)),
      outlinedButtonTheme: OutlinedButtonThemeData(style: OutlinedButton.styleFrom(
        foregroundColor: p.primary, shape: sm, side: BorderSide(color: p.borderStrong))),
      textButtonTheme: TextButtonThemeData(style: TextButton.styleFrom(
        foregroundColor: p.primary, shape: sm)),
      cardTheme: CardThemeData(
        color: p.surface, surfaceTintColor: Colors.transparent, elevation: 0,
        margin: EdgeInsets.zero,
        shape: RoundedRectangleBorder(borderRadius: md, side: BorderSide(color: p.border))),
      inputDecorationTheme: InputDecorationTheme(
        filled: true, fillColor: p.surface,
        border: inputBorder(p.borderStrong),
        enabledBorder: inputBorder(p.borderStrong),
        focusedBorder: inputBorder(p.primary, 2),
        errorBorder: inputBorder(p.danger),
        focusedErrorBorder: inputBorder(p.danger, 2),
        labelStyle: TextStyle(color: p.muted), hintStyle: TextStyle(color: p.muted)),
      chipTheme: ChipThemeData(
        backgroundColor: p.surface2, selectedColor: p.primary.withValues(alpha: 0.16),
        side: BorderSide(color: p.border), shape: sm,
        labelStyle: TextStyle(color: p.text, fontFamily: fontFamily)),
      // Six tabs on a 375pt phone leave ~62pt each: labels are one short word at 11pt with tightened
      // tracking, so none wraps (shell.dart keeps them unscaled, like iOS tab bars).
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: p.surface, surfaceTintColor: Colors.transparent,
        indicatorColor: p.primary.withValues(alpha: 0.16),
        labelTextStyle: WidgetStateProperty.resolveWith((states) => TextStyle(
          fontFamily: fontFamily, fontFamilyFallback: fontFallback,
          fontSize: 11, height: 1.2, letterSpacing: -0.4,
          fontWeight: states.contains(WidgetState.selected) ? FontWeight.w700 : FontWeight.w500,
          color: states.contains(WidgetState.selected) ? p.text : p.muted)),
        iconTheme: WidgetStateProperty.resolveWith((states) => IconThemeData(size: 24,
          color: states.contains(WidgetState.selected) ? p.primaryStrong : p.muted))),
      bottomNavigationBarTheme: BottomNavigationBarThemeData(
        backgroundColor: p.surface, selectedItemColor: p.primary,
        unselectedItemColor: p.muted),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: p.surface2, contentTextStyle: TextStyle(color: p.text, fontFamily: fontFamily, fontSize: readingSize),
        actionTextColor: p.primary, behavior: SnackBarBehavior.floating,
        shape: RoundedRectangleBorder(borderRadius: md, side: BorderSide(color: p.border))),
    );
  }
}
