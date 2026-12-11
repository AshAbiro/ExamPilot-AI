import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';
import 'package:student_app/core/routing/routes.dart';

import '../support/fake_http.dart';
import '../support/fixtures.dart';
import '../support/practice_fixtures.dart';
import '../support/sign_in.dart';
import '../support/test_app.dart';

Map<String, Object?> _me() => <String, Object?>{
  'user': tokenJson()['user'],
  'profile': <String, Object?>{
    'target_exam_slug': null,
    'target_exam_date': null,
    'target_band': '6.5',
    'current_level': 'intermediate',
    'preferred_language': 'en',
    'daily_study_minutes': 30,
    'subject_slugs': <String>[],
    'notify_study_reminders': false,
    'notify_product_updates': false,
    'onboarding_completed_at': null,
  },
};

void main() {
  testWidgets('a learner saves goals and deletes their account', (tester) async {
    Map<String, Object?>? patched;
    Map<String, Object?>? deleted;
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.practice,
      handler: (request) => switch ((request.method, request.uri.path)) {
        (_, '/api/v1/auth/login') => FakeResponse.json(200, tokenJson()),
        (_, '/api/v1/attempts') => FakeResponse.json(200, pageJson(<Map<String, Object?>>[])),
        (_, '/api/v1/exams') => FakeResponse.json(200, pageJson(<Map<String, Object?>>[])),
        ('GET', '/api/v1/me') => FakeResponse.json(200, _me()),
        ('PATCH', '/api/v1/me/profile') => () {
          patched = requestBody(request);
          return FakeResponse.json(200, _me()['profile']);
        }(),
        ('DELETE', '/api/v1/me') => () {
          deleted = requestBody(request);
          return const FakeResponse.raw(204, '');
        }(),
        _ => throw StateError('Unexpected request to ${request.method} ${request.uri}'),
      },
    );
    await signIn(tester);
    unawaited(tester.element(find.byType(Scaffold).first).push<void>(AppRoutes.account));
    await tester.pumpAndSettle();

    expect(find.text('learner@example.org'), findsOneWidget);
    expect(find.text('6.5'), findsOneWidget);
    expect(find.text('Intermediate'), findsOneWidget);

    final save = find.text('Save goals');
    await tester.ensureVisible(save);
    await tester.tap(save);
    await tester.pumpAndSettle();
    expect(patched, containsPair('target_band', '6.5'));
    expect(patched, containsPair('daily_study_minutes', 30));
    expect(patched, containsPair('complete_onboarding', true));
    expect(find.text('Goals saved'), findsOneWidget);
    await tester.pump(const Duration(seconds: 5)); // let the snackbar go away
    await tester.pumpAndSettle();

    final delete = find.widgetWithText(OutlinedButton, 'Delete account');
    await tester.ensureVisible(delete);
    await tester.tap(delete);
    await tester.pumpAndSettle();
    await tester.enterText(
      find.descendant(of: find.byType(AlertDialog), matching: find.byType(TextField)),
      'correct horse battery',
    );
    await tester.tap(find.widgetWithText(FilledButton, 'Delete account'));
    await tester.pumpAndSettle();

    expect(deleted, <String, Object?>{'password': 'correct horse battery', 'confirm': true});
    expect(find.text('learner@example.org'), findsNothing); // signed out and back home
  });
}
