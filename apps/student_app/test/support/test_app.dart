import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:student_app/app/app.dart';
import 'package:student_app/core/network/network_providers.dart';
import 'package:student_app/core/routing/app_router.dart';
import 'package:student_app/core/routing/routes.dart';
import 'package:student_app/core/storage/preferences.dart';

import 'fake_http.dart';

const Size phoneSize = Size(400, 860);
const Size tabletSize = Size(900, 1000);
const Size desktopSize = Size(1400, 900);

/// Pumps the full app with fake HTTP and in-memory preferences.
Future<FakeHttpAdapter> pumpTestApp(
  WidgetTester tester, {
  required FakeHandler handler,
  Size size = phoneSize,
  String initialLocation = AppRoutes.home,
  Map<String, Object> preferences = const <String, Object>{'settings.locale': 'en'},
}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);

  SharedPreferences.setMockInitialValues(preferences);
  final prefs = await SharedPreferences.getInstance();
  final adapter = FakeHttpAdapter(handler);
  final router = buildAppRouter(initialLocation: initialLocation);
  addTearDown(router.dispose);

  await tester.pumpWidget(
    ProviderScope(
      retry: (retryCount, error) => null,
      overrides: [
        sharedPreferencesProvider.overrideWithValue(prefs),
        // The address shown in the UI must match the fake client in use.
        apiBaseUrlProvider.overrideWithValue(testBaseUrl),
        dioProvider.overrideWithValue(fakeDio(adapter)),
        appRouterProvider.overrideWithValue(router),
      ],
      child: const ExamPilotApp(),
    ),
  );
  await tester.pumpAndSettle();
  return adapter;
}

/// A handler for screens that must not call the API.
FakeResponse noNetwork(RequestOptions request) =>
    throw StateError('Unexpected request to ${request.uri}');
