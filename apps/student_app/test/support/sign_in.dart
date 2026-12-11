import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

/// Signs in through the app's sign-in screen with the fake server's learner.
Future<void> signIn(WidgetTester tester) async {
  await tester.tap(find.widgetWithText(FilledButton, 'Sign in'));
  await tester.pumpAndSettle();
  await tester.enterText(find.widgetWithText(TextFormField, 'Email'), 'learner@example.org');
  await tester.enterText(find.widgetWithText(TextFormField, 'Password'), 'correct horse battery');
  await tester.tap(find.widgetWithText(FilledButton, 'Sign in'));
  await tester.pumpAndSettle();
}
