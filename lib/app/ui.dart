// 작업일 2026-12-10 · 작업자 최현준

import 'package:flutter/material.dart';

const green = Color(0xff087f54);
const ink = Color(0xff12352b);
const muted = Color(0xff63776f);
const tintedInk = Color(0xff53675f);
const mint = Color(0xffe1f5e8);
const surfaceMuted = Color(0xfff4f7f5);
const line = Color(0xffdce7e0);
const outline = Color(0xff72877e);

class BikeColors extends ThemeExtension<BikeColors> {
  const BikeColors({
    this.prediction = const Color(0xff3265a8),
    this.predictionSurface = const Color(0xffeaf0fa),
    this.warning = const Color(0xff8a4700),
    this.warningSurface = const Color(0xfffff2dd),
    this.map = const Color(0xffe6efe7),
    this.park = const Color(0xffcbe1c8),
    this.empty = const Color(0xffc24145),
  });

  final Color prediction,
      predictionSurface,
      warning,
      warningSurface,
      map,
      park,
      empty;

  @override
  BikeColors copyWith({
    Color? prediction,
    Color? predictionSurface,
    Color? warning,
    Color? warningSurface,
    Color? map,
    Color? park,
    Color? empty,
  }) => BikeColors(
    prediction: prediction ?? this.prediction,
    predictionSurface: predictionSurface ?? this.predictionSurface,
    warning: warning ?? this.warning,
    warningSurface: warningSurface ?? this.warningSurface,
    map: map ?? this.map,
    park: park ?? this.park,
    empty: empty ?? this.empty,
  );

  @override
  BikeColors lerp(BikeColors? other, double t) => other == null
      ? this
      : BikeColors(
          prediction: Color.lerp(prediction, other.prediction, t)!,
          predictionSurface: Color.lerp(
            predictionSurface,
            other.predictionSurface,
            t,
          )!,
          warning: Color.lerp(warning, other.warning, t)!,
          warningSurface: Color.lerp(warningSurface, other.warningSurface, t)!,
          map: Color.lerp(map, other.map, t)!,
          park: Color.lerp(park, other.park, t)!,
          empty: Color.lerp(empty, other.empty, t)!,
        );
}

extension BikeContext on BuildContext {
  BikeColors get bike => Theme.of(this).extension<BikeColors>()!;
  TextTheme get type => Theme.of(this).textTheme;
}

TextStyle _style(double size, double leading, FontWeight weight, Color color) =>
    TextStyle(
      fontFamily: 'Noto Sans KR',
      fontSize: size,
      height: leading / size,
      fontWeight: weight,
      fontVariations: [FontVariation.weight(weight.value.toDouble())],
      fontFeatures: const [FontFeature.tabularFigures()],
      color: color,
    );

ThemeData buildTheme() {
  final scheme = ColorScheme.fromSeed(seedColor: green).copyWith(
    primary: green,
    onPrimary: Colors.white,
    primaryContainer: mint,
    onPrimaryContainer: ink,
    surface: Colors.white,
    onSurface: ink,
    onSurfaceVariant: muted,
    outline: outline,
    outlineVariant: line,
    error: const Color(0xffa32730),
    errorContainer: const Color(0xfffdebed),
  );
  const inputRadius = BorderRadius.all(Radius.circular(12));
  return ThemeData(
    colorScheme: scheme,
    scaffoldBackgroundColor: Colors.white,
    fontFamily: 'Noto Sans KR',
    useMaterial3: true,
    extensions: const [BikeColors()],
    textTheme: TextTheme(
      headlineLarge: _style(32, 42, FontWeight.w700, ink),
      headlineSmall: _style(24, 32, FontWeight.w700, ink),
      titleMedium: _style(18, 26, FontWeight.w700, ink),
      bodyLarge: _style(16, 24, FontWeight.w400, ink),
      bodyMedium: _style(14, 21, FontWeight.w400, ink),
      bodySmall: _style(14, 21, FontWeight.w400, muted),
      labelLarge: _style(14, 20, FontWeight.w600, ink),
      labelSmall: _style(12, 18, FontWeight.w500, muted),
    ),
    appBarTheme: const AppBarTheme(
      backgroundColor: Colors.white,
      foregroundColor: ink,
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(0, 54),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: const Size(0, 52),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      ),
    ),
    inputDecorationTheme: const InputDecorationThemeData(
      border: OutlineInputBorder(
        borderRadius: inputRadius,
        borderSide: BorderSide(color: outline),
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: inputRadius,
        borderSide: BorderSide(color: outline),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: inputRadius,
        borderSide: BorderSide(color: green, width: 2),
      ),
      constraints: BoxConstraints(minHeight: 52),
      contentPadding: EdgeInsets.symmetric(horizontal: 14, vertical: 14),
    ),
    focusColor: green.withValues(alpha: .16),
  );
}

class PageContent extends StatelessWidget {
  const PageContent({
    super.key,
    required this.children,
    this.maxWidth = 480,
    this.padding = const EdgeInsets.all(20),
  });

  final List<Widget> children;
  final double maxWidth;
  final EdgeInsets padding;

  @override
  Widget build(BuildContext context) => SafeArea(
    bottom: false,
    child: SingleChildScrollView(
      padding: padding,
      keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
      child: Center(
        child: ConstrainedBox(
          constraints: BoxConstraints(maxWidth: maxWidth),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: children,
          ),
        ),
      ),
    ),
  );
}

class PageHeading extends StatelessWidget {
  const PageHeading(this.title, {super.key, this.subtitle});
  final String title;
  final String? subtitle;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Semantics(
        header: true,
        child: Text(title, style: context.type.headlineSmall),
      ),
      if (subtitle case final value?) ...[
        const SizedBox(height: 6),
        Text(value, style: context.type.bodySmall),
      ],
    ],
  );
}

class Panel extends StatelessWidget {
  const Panel({
    super.key,
    required this.child,
    this.color = surfaceMuted,
    this.padding = const EdgeInsets.all(16),
  });
  final Widget child;
  final Color color;
  final EdgeInsets padding;

  @override
  Widget build(BuildContext context) => Container(
    padding: padding,
    decoration: BoxDecoration(
      color: color,
      borderRadius: BorderRadius.circular(16),
    ),
    child: child,
  );
}

class PrimaryAction extends StatelessWidget {
  const PrimaryAction(
    this.label, {
    super.key,
    required this.onPressed,
    this.busy = false,
  });
  final String label;
  final VoidCallback? onPressed;
  final bool busy;

  @override
  Widget build(BuildContext context) => FilledButton(
    onPressed: busy ? null : onPressed,
    child: busy
        ? Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              const SizedBox.square(
                dimension: 17,
                child: CircularProgressIndicator(strokeWidth: 2),
              ),
              const SizedBox(width: 10),
              Flexible(child: Text(label)),
            ],
          )
        : Text(label, textAlign: TextAlign.center),
  );
}

class MessagePanel extends StatelessWidget {
  const MessagePanel(
    this.message, {
    super.key,
    this.action,
    this.actionLabel = '다시 시도',
    this.loading = false,
  });
  final String message, actionLabel;
  final VoidCallback? action;
  final bool loading;

  @override
  Widget build(BuildContext context) => Panel(
    child: Column(
      children: [
        if (loading) ...[
          const CircularProgressIndicator(),
          const SizedBox(height: 16),
        ],
        Semantics(
          liveRegion: true,
          child: Text(message, textAlign: TextAlign.center),
        ),
        if (action != null)
          TextButton(onPressed: action, child: Text(actionLabel)),
      ],
    ),
  );
}

class FieldLabel extends StatelessWidget {
  const FieldLabel(this.label, {super.key, required this.child});
  final String label;
  final Widget child;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text(label, style: context.type.labelLarge),
      const SizedBox(height: 8),
      child,
      const SizedBox(height: 16),
    ],
  );
}

class FormError extends StatelessWidget {
  const FormError(this.message, {super.key});
  final String message;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 12),
    child: Semantics(
      liveRegion: true,
      child: Text(
        message,
        style: TextStyle(color: Theme.of(context).colorScheme.error),
      ),
    ),
  );
}

String? requiredInput(String? value) =>
    value == null || value.trim().isEmpty ? '내용을 입력해 주세요.' : null;

void go(BuildContext context, String name) =>
    Navigator.of(context).pushNamedAndRemoveUntil(name, (_) => false);

class BikeNav extends StatelessWidget {
  const BikeNav({super.key, required this.index, this.admin = false});
  final int index;
  final bool admin;

  @override
  Widget build(BuildContext context) {
    final tabs = admin
        ? const [
            ('대시보드', '/admin/dashboard', Icons.dashboard_outlined),
            ('통계', '/admin/stats', Icons.bar_chart),
            ('문의 관리', '/admin/tickets', Icons.inbox_outlined),
          ]
        : const [
            ('지도', '/map', Icons.map_outlined),
            ('문의', '/support/new', Icons.chat_bubble_outline),
            ('관리자', '/admin/dashboard', Icons.person_outline),
          ];
    return Material(
      color: Colors.white,
      child: DecoratedBox(
        decoration: const BoxDecoration(
          border: Border(top: BorderSide(color: line)),
        ),
        child: SafeArea(
          top: false,
          child: Row(
            children: [
              for (final (i, tab) in tabs.indexed)
                Expanded(
                  child: Semantics(
                    selected: i == index,
                    child: InkWell(
                      onTap: () {
                        if (ModalRoute.of(context)?.settings.name != tab.$2) {
                          go(context, tab.$2);
                        }
                      },
                      child: ConstrainedBox(
                        constraints: const BoxConstraints(minHeight: 64),
                        child: Padding(
                          padding: const EdgeInsets.symmetric(
                            vertical: 8,
                            horizontal: 4,
                          ),
                          child: Column(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(
                                tab.$3,
                                size: 19,
                                color: i == index ? green : muted,
                              ),
                              Text(
                                tab.$1,
                                textAlign: TextAlign.center,
                                style: context.type.labelLarge?.copyWith(
                                  color: i == index ? green : muted,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}
