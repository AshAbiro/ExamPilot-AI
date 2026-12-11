import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:student_app/core/routing/routes.dart';

import '../support/fake_http.dart';
import '../support/fixtures.dart';
import '../support/practice_fixtures.dart';
import '../support/sign_in.dart';
import '../support/test_app.dart';

Map<String, Object?> _status({required bool available, int used = 0}) => <String, Object?>{
  'available': available,
  'daily_limit': 20,
  'used_today': used,
};

Map<String, Object?> _revealed() => choiceItemJson(
  locked: true,
  response: <String>['A'],
  feedback: <String, Object?>{
    'score_fraction': '0.0000',
    'points_awarded': '0.00',
    'correct': false,
    'answer_key': <String, Object?>{
      'correct': <String>['B'],
    },
    'explanation': "'Enormous' means very large.",
  },
);

/// Signing in lands on Practice; go back to the tutor tab.
Future<void> _openTutorTab(WidgetTester tester) async {
  await tester.tap(find.text('AI Tutor').last);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('without an AI service the tutor says so and offers no input', (tester) async {
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.tutor,
      handler: (request) => switch (request.uri.path) {
        '/api/v1/auth/login' => FakeResponse.json(200, tokenJson()),
        '/api/v1/tutor/status' => FakeResponse.json(200, _status(available: false)),
        _ => throw StateError('Unexpected request to ${request.uri}'),
      },
    );

    expect(
      find.text('Sign in to ask the AI tutor about questions you have already answered.'),
      findsOneWidget,
    );
    await signIn(tester);
    await _openTutorTab(tester);

    expect(find.text('The AI tutor is not available yet'), findsOneWidget);
    expect(find.byType(TextField), findsNothing);
  });

  testWidgets("the tutor tab shows how to use it and today's usage", (tester) async {
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.tutor,
      handler: (request) => switch (request.uri.path) {
        '/api/v1/auth/login' => FakeResponse.json(200, tokenJson()),
        '/api/v1/tutor/status' => FakeResponse.json(200, _status(available: true, used: 3)),
        _ => throw StateError('Unexpected request to ${request.uri}'),
      },
    );
    await signIn(tester);
    await _openTutorTab(tester);

    expect(find.text('How it works'), findsOneWidget);
    expect(find.text('Explanations used today: 3 of 20'), findsOneWidget);
    expect(find.textContaining('not official exam material'), findsOneWidget);
  });

  testWidgets('a revealed answer can be explained when the tutor is available', (tester) async {
    Map<String, Object?>? asked;
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.practice,
      handler: (request) {
        final path = request.uri.path;
        return switch ((request.method, path)) {
          (_, '/api/v1/auth/login') => FakeResponse.json(200, tokenJson()),
          ('GET', '/api/v1/attempts') => FakeResponse.json(200, pageJson(<Map<String, Object?>>[])),
          ('POST', '/api/v1/attempts') => FakeResponse.json(
            201,
            attemptJson(items: <Map<String, Object?>>[_revealed()]),
          ),
          (_, '/api/v1/attempts/attempt-1') => FakeResponse.json(
            200,
            attemptJson(items: <Map<String, Object?>>[_revealed()]),
          ),
          (_, '/api/v1/tutor/status') => FakeResponse.json(200, _status(available: true)),
          ('POST', '/api/v1/tutor/attempts/attempt-1/items/1/explain') => () {
            asked = requestBody(request);
            return FakeResponse.json(200, <String, Object?>{
              'text': 'B is right because enormous means very large.',
              'provider': 'mock',
              'model': 'mock-model',
              'notice': 'AI-generated study help. It is not official exam material.',
              'daily_limit': 20,
              'used_today': 1,
            });
          }(),
          _ => throw StateError('Unexpected request to ${request.method} ${request.uri}'),
        };
      },
    );
    await signIn(tester);
    final start = find.text('Start');
    await tester.ensureVisible(start);
    await tester.tap(start);
    await tester.pumpAndSettle();

    final explain = find.text('Explain with AI tutor');
    await tester.ensureVisible(explain);
    await tester.tap(explain);
    await tester.pumpAndSettle();
    await tester.enterText(
      find.widgetWithText(TextField, 'Your question (optional)'),
      'Why not A?',
    );
    await tester.tap(find.widgetWithText(FilledButton, 'Ask'));
    await tester.pumpAndSettle();

    expect(asked, <String, Object?>{'question': 'Why not A?'});
    expect(find.text('B is right because enormous means very large.'), findsOneWidget);
    expect(find.text('AI-generated study help. It is not official exam material.'), findsOneWidget);
    expect(find.text('Explanations used today: 1 of 20'), findsOneWidget);
  });
}
