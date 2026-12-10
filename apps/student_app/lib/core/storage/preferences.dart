import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Overridden in `main()` (and in tests) with a loaded instance, so reading
/// preferences never needs `await` inside widgets.
final sharedPreferencesProvider = Provider<SharedPreferences>(
  (ref) => throw UnimplementedError('sharedPreferencesProvider must be overridden'),
);

/// Preference keys. Only non-sensitive UI settings are stored here.
abstract final class PreferenceKeys {
  static const String themeMode = 'settings.theme_mode';
  static const String localeCode = 'settings.locale';
  static const String apiBaseUrl = 'settings.api_base_url';
}
