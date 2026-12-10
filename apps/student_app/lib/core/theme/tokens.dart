import 'package:material_ui/material_ui.dart';

/// Design tokens. Screens use these instead of literal numbers so spacing,
/// shape and layout stay consistent across mobile and desktop.
abstract final class AppSpacing {
  static const double xxs = 2;
  static const double xs = 4;
  static const double sm = 8;
  static const double md = 12;
  static const double lg = 16;
  static const double xl = 24;
  static const double xxl = 32;
  static const double xxxl = 48;
}

abstract final class AppRadius {
  static const double sm = 8;
  static const double md = 12;
  static const double lg = 16;
  static const double xl = 24;

  static const BorderRadius card = BorderRadius.all(Radius.circular(md));
  static const BorderRadius chip = BorderRadius.all(Radius.circular(sm));
}

abstract final class AppElevation {
  static const double none = 0;
  static const double low = 1;
  static const double medium = 3;
  static const double high = 6;
}

/// Material 3 window size classes.
abstract final class AppBreakpoints {
  /// Below this width: bottom navigation bar.
  static const double compact = 600;

  /// From this width: two-column grids.
  static const double medium = 840;

  /// From this width: extended navigation rail with labels.
  static const double expanded = 1200;

  /// Readable line length for content.
  static const double maxContentWidth = 960;
}

abstract final class AppSizes {
  /// Minimum interactive size (accessibility guideline).
  static const double minTouchTarget = 48;
  static const double iconSm = 16;
  static const double iconMd = 24;
  static const double iconLg = 40;
  static const double iconXl = 64;
}

abstract final class AppColors {
  /// Brand seed. Material 3 derives an accessible light/dark scheme from it.
  static const Color seed = Color(0xFF0B6E4F);
}
