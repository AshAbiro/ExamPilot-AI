import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../config/app_config.dart';
import '../storage/preferences.dart';

/// User-adjustable settings. A null [localeCode] follows the device language.
@immutable
class AppSettings {
  const AppSettings({
    required this.themeMode,
    required this.localeCode,
    required this.apiBaseUrl,
    required this.isCustomApiBaseUrl,
  });

  final ThemeMode themeMode;
  final String? localeCode;
  final String apiBaseUrl;
  final bool isCustomApiBaseUrl;

  Locale? get locale => localeCode == null ? null : Locale(localeCode!);

  AppSettings copyWith({
    ThemeMode? themeMode,
    String? Function()? localeCode,
    String? apiBaseUrl,
    bool? isCustomApiBaseUrl,
  }) {
    return AppSettings(
      themeMode: themeMode ?? this.themeMode,
      localeCode: localeCode != null ? localeCode() : this.localeCode,
      apiBaseUrl: apiBaseUrl ?? this.apiBaseUrl,
      isCustomApiBaseUrl: isCustomApiBaseUrl ?? this.isCustomApiBaseUrl,
    );
  }
}

const Set<String> supportedLocaleCodes = <String>{'en', 'bn'};

class SettingsController extends Notifier<AppSettings> {
  @override
  AppSettings build() {
    final prefs = ref.watch(sharedPreferencesProvider);
    final storedTheme = prefs.getString(PreferenceKeys.themeMode);
    final storedLocale = prefs.getString(PreferenceKeys.localeCode);
    final storedUrl = prefs.getString(PreferenceKeys.apiBaseUrl);
    final validUrl = storedUrl == null ? null : normalizeApiBaseUrl(storedUrl);
    return AppSettings(
      themeMode: ThemeMode.values.firstWhere(
        (mode) => mode.name == storedTheme,
        orElse: () => ThemeMode.system,
      ),
      localeCode: supportedLocaleCodes.contains(storedLocale) ? storedLocale : null,
      apiBaseUrl: validUrl ?? AppConfig.defaultApiBaseUrl(),
      isCustomApiBaseUrl: validUrl != null,
    );
  }

  Future<void> setThemeMode(ThemeMode mode) async {
    state = state.copyWith(themeMode: mode);
    await ref.read(sharedPreferencesProvider).setString(PreferenceKeys.themeMode, mode.name);
  }

  /// Pass null to follow the device language.
  Future<void> setLocaleCode(String? code) async {
    if (code != null && !supportedLocaleCodes.contains(code)) {
      throw ArgumentError.value(code, 'code', 'Unsupported locale');
    }
    state = state.copyWith(localeCode: () => code);
    final prefs = ref.read(sharedPreferencesProvider);
    if (code == null) {
      await prefs.remove(PreferenceKeys.localeCode);
    } else {
      await prefs.setString(PreferenceKeys.localeCode, code);
    }
  }

  /// Returns false (and changes nothing) when [input] is not a valid URL.
  Future<bool> setApiBaseUrl(String input) async {
    final normalized = normalizeApiBaseUrl(input);
    if (normalized == null) {
      return false;
    }
    state = state.copyWith(apiBaseUrl: normalized, isCustomApiBaseUrl: true);
    await ref.read(sharedPreferencesProvider).setString(PreferenceKeys.apiBaseUrl, normalized);
    return true;
  }

  Future<void> resetApiBaseUrl() async {
    state = state.copyWith(apiBaseUrl: AppConfig.defaultApiBaseUrl(), isCustomApiBaseUrl: false);
    await ref.read(sharedPreferencesProvider).remove(PreferenceKeys.apiBaseUrl);
  }
}

final settingsControllerProvider = NotifierProvider<SettingsController, AppSettings>(
  SettingsController.new,
);
