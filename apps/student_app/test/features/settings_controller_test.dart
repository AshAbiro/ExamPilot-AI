import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:student_app/core/config/app_config.dart';
import 'package:student_app/core/network/network_providers.dart';
import 'package:student_app/core/settings/app_settings.dart';
import 'package:student_app/core/storage/preferences.dart';

Future<ProviderContainer> makeContainer(Map<String, Object> values) async {
  SharedPreferences.setMockInitialValues(values);
  final prefs = await SharedPreferences.getInstance();
  final container = ProviderContainer(
    overrides: [sharedPreferencesProvider.overrideWithValue(prefs)],
  );
  addTearDown(container.dispose);
  return container;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('defaults: system theme, device language, default server', () async {
    final container = await makeContainer(<String, Object>{});

    final settings = container.read(settingsControllerProvider);

    expect(settings.themeMode, ThemeMode.system);
    expect(settings.locale, isNull);
    expect(settings.apiBaseUrl, AppConfig.defaultApiBaseUrl());
    expect(settings.isCustomApiBaseUrl, isFalse);
  });

  test('invalid stored values are ignored', () async {
    final container = await makeContainer(<String, Object>{
      PreferenceKeys.themeMode: 'neon',
      PreferenceKeys.localeCode: 'xx',
      PreferenceKeys.apiBaseUrl: 'ftp://nope',
    });

    final settings = container.read(settingsControllerProvider);

    expect(settings.themeMode, ThemeMode.system);
    expect(settings.localeCode, isNull);
    expect(settings.isCustomApiBaseUrl, isFalse);
  });

  test('changes are applied and persisted', () async {
    final container = await makeContainer(<String, Object>{});
    final controller = container.read(settingsControllerProvider.notifier);

    await controller.setThemeMode(ThemeMode.dark);
    await controller.setLocaleCode('bn');
    expect(await controller.setApiBaseUrl('http://192.168.0.10:8000/'), isTrue);

    final prefs = container.read(sharedPreferencesProvider);
    expect(prefs.getString(PreferenceKeys.themeMode), 'dark');
    expect(prefs.getString(PreferenceKeys.localeCode), 'bn');
    expect(prefs.getString(PreferenceKeys.apiBaseUrl), 'http://192.168.0.10:8000');
    expect(container.read(apiBaseUrlProvider), 'http://192.168.0.10:8000');
    expect(container.read(dioProvider).options.baseUrl, 'http://192.168.0.10:8000');
  });

  test('an invalid server address is rejected without changing state', () async {
    final container = await makeContainer(<String, Object>{});
    final controller = container.read(settingsControllerProvider.notifier);
    final before = container.read(settingsControllerProvider).apiBaseUrl;

    expect(await controller.setApiBaseUrl('not a url'), isFalse);
    expect(container.read(settingsControllerProvider).apiBaseUrl, before);
  });

  test('reset restores the default server and following the device language', () async {
    final container = await makeContainer(<String, Object>{
      PreferenceKeys.apiBaseUrl: 'https://api.example.org',
      PreferenceKeys.localeCode: 'bn',
    });
    final controller = container.read(settingsControllerProvider.notifier);
    expect(container.read(settingsControllerProvider).isCustomApiBaseUrl, isTrue);

    await controller.resetApiBaseUrl();
    await controller.setLocaleCode(null);

    final settings = container.read(settingsControllerProvider);
    expect(settings.apiBaseUrl, AppConfig.defaultApiBaseUrl());
    expect(settings.isCustomApiBaseUrl, isFalse);
    expect(settings.localeCode, isNull);
    expect(container.read(sharedPreferencesProvider).getString(PreferenceKeys.localeCode), isNull);
  });
}
