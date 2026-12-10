// End-to-end check against a running ExamPilot backend with the development
// seed loaded. Run from apps/student_app, for example on Windows:
//
//   flutter test integration_test -d windows --dart-define=API_BASE_URL=http://127.0.0.1:8000
//
// On the Android emulator use http://10.0.2.2:8000.
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:student_app/app/app.dart';
import 'package:student_app/core/storage/preferences.dart';

Future<void> pumpUntilFound(
  WidgetTester tester,
  Finder finder, {
  Duration timeout = const Duration(seconds: 20),
}) async {
  final deadline = DateTime.now().add(timeout);
  while (DateTime.now().isBefore(deadline)) {
    await tester.pump(const Duration(milliseconds: 250));
    if (finder.evaluate().isNotEmpty) {
      return;
    }
  }
  fail('Timed out waiting for $finder');
}

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('exam registry loads from the live backend', (tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{'settings.locale': 'en'});
    final prefs = await SharedPreferences.getInstance();

    await tester.pumpWidget(
      ProviderScope(
        retry: (retryCount, error) => null,
        overrides: [sharedPreferencesProvider.overrideWithValue(prefs)],
        child: const ExamPilotApp(),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Exams').first);
    await pumpUntilFound(tester, find.text('IELTS Academic'));

    await tester.tap(find.text('IELTS Academic'));
    await pumpUntilFound(tester, find.text('Listening'));
    expect(find.text('Cannot reach the server'), findsNothing);
  });

  testWidgets('server status reports ready', (tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{'settings.locale': 'en'});
    final prefs = await SharedPreferences.getInstance();

    await tester.pumpWidget(
      ProviderScope(
        retry: (retryCount, error) => null,
        overrides: [sharedPreferencesProvider.overrideWithValue(prefs)],
        child: const ExamPilotApp(),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byIcon(Icons.dns_outlined));
    await pumpUntilFound(tester, find.text('Server is ready'));
  });
}
