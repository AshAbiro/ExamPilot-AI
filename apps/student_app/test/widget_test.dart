// Smoke test: the app starts and shows the home screen without network access.
// (This file also stops `flutter create` from adding its counter-app sample test.)
import 'package:flutter_test/flutter_test.dart';

import 'support/test_app.dart';

void main() {
  testWidgets('app starts on the home screen', (tester) async {
    await pumpTestApp(tester, handler: noNetwork);

    expect(find.text('ExamPilot AI'), findsWidgets);
    expect(find.text('Browse exams'), findsOneWidget);
  });
}
