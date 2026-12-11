import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:student_app/core/routing/routes.dart';

import '../support/fake_http.dart';
import '../support/fixtures.dart';
import '../support/practice_fixtures.dart';
import '../support/test_app.dart';

Future<void> signIn(WidgetTester tester) async {
  await tester.tap(find.widgetWithText(FilledButton, 'Sign in'));
  await tester.pumpAndSettle();
  await tester.enterText(find.widgetWithText(TextFormField, 'Email'), 'learner@example.org');
  await tester.enterText(find.widgetWithText(TextFormField, 'Password'), 'correct horse battery');
  await tester.tap(find.widgetWithText(FilledButton, 'Sign in'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('signing in shows the learner and their attempts', (tester) async {
    final adapter = await pumpTestApp(
      tester,
      initialLocation: AppRoutes.practice,
      handler: (request) => switch (request.uri.path) {
        '/api/v1/auth/login' => FakeResponse.json(200, tokenJson()),
        '/api/v1/attempts' => FakeResponse.json(200, pageJson(<Map<String, Object?>>[])),
        _ => throw StateError('Unexpected request to ${request.uri}'),
      },
    );

    expect(find.text('Sign in to practise'), findsOneWidget);
    await signIn(tester);

    expect(find.text('Signed in as Rumi'), findsOneWidget);
    expect(find.text('No attempts yet.'), findsOneWidget);
    final paths = adapter.requests.map((uri) => uri.path).toList();
    expect(paths, <String>['/api/v1/auth/login', '/api/v1/attempts']);
  });

  testWidgets('wrong credentials show the server message', (tester) async {
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.practice,
      handler: (request) =>
          errorEnvelope(401, 'unauthorized', 'The e-mail address or password is incorrect.'),
    );

    await signIn(tester);

    expect(find.text('The e-mail address or password is incorrect.'), findsOneWidget);
    expect(find.text('Signed in as Rumi'), findsNothing);
  });

  testWidgets('practice answers are checked by the server and then locked', (tester) async {
    final checked = choiceItemJson(
      locked: true,
      response: <String>['B'],
      feedback: <String, Object?>{
        'score_fraction': '1.0000',
        'points_awarded': '1.00',
        'correct': true,
        'answer_key': <String, Object?>{
          'correct': <String>['B'],
        },
        'explanation': "'Enormous' means very large.",
      },
    );
    Map<String, Object?>? sentAnswer;
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.practice,
      handler: (request) {
        final path = request.uri.path;
        if (path == '/api/v1/auth/login') {
          return FakeResponse.json(200, tokenJson());
        }
        if (path == '/api/v1/attempts' && request.method == 'GET') {
          return FakeResponse.json(200, pageJson(<Map<String, Object?>>[]));
        }
        if (path == '/api/v1/attempts' && request.method == 'POST') {
          expect(request.headers['Authorization'], 'Bearer access-1');
          expect(requestBody(request)['mode'], 'practice');
          return FakeResponse.json(201, attemptJson());
        }
        if (path == '/api/v1/attempts/attempt-1') {
          return FakeResponse.json(200, attemptJson());
        }
        if (path == '/api/v1/attempts/attempt-1/items/1') {
          sentAnswer = requestBody(request);
          return FakeResponse.json(200, checked);
        }
        throw StateError('Unexpected request to ${request.method} ${request.uri}');
      },
    );
    await signIn(tester);

    final start = find.text('Start');
    await tester.ensureVisible(start);
    await tester.tap(start);
    await tester.pumpAndSettle();

    expect(find.text("Which word means 'very large'?"), findsOneWidget);
    expect(find.text('Correct'), findsNothing); // nothing revealed before answering

    await tester.tap(find.text('B. enormous'));
    await tester.pump();
    final check = find.text('Check answer');
    await tester.ensureVisible(check);
    await tester.tap(check);
    await tester.pumpAndSettle();

    expect(sentAnswer, <String, Object?>{
      'response': <Object?>['B'],
    });
    expect(find.text('Correct'), findsOneWidget);
    expect(find.text("'Enormous' means very large."), findsOneWidget);
    expect(find.text('Check answer'), findsNothing); // locked
  });

  testWidgets('progress shows server-computed results after sign-in', (tester) async {
    Map<String, Object?>? started;
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.progress,
      handler: (request) => switch ((request.method, request.uri.path)) {
        (_, '/api/v1/auth/login') => FakeResponse.json(200, tokenJson()),
        ('POST', '/api/v1/attempts') => () {
          started = requestBody(request);
          return FakeResponse.json(201, attemptJson());
        }(),
        (_, '/api/v1/attempts/attempt-1') => FakeResponse.json(200, attemptJson()),
        (_, '/api/v1/attempts') => FakeResponse.json(200, pageJson(<Map<String, Object?>>[])),
        (_, '/api/v1/me/study-plan') => FakeResponse.json(200, <String, Object?>{
          'review_due': 1,
          'review_scheduled': 1,
          'next_review_at': null,
          'answered_today': 2,
          'streak_days': 2,
          'days_to_exam': null,
          'weak_areas': <Object?>[],
          'recommendations': <Object?>[
            <String, Object?>{
              'kind': 'review',
              'question_count': 1,
              'key': null,
              'label': null,
              'accuracy_percent': null,
              'questions': null,
            },
            <String, Object?>{
              'kind': 'weak_question_type',
              'question_count': 10,
              'key': 'multiple_choice',
              'label': null,
              'accuracy_percent': '20.0',
              'questions': 5,
            },
          ],
          'rules': <String, Object?>{},
        }),
        (_, '/api/v1/me/progress') => FakeResponse.json(200, <String, Object?>{
          'submitted_attempts': 1,
          'unfinished_attempts': 0,
          'answered_questions': 2,
          'accuracy_percent': '60.0',
          'by_question_type': <Object?>[
            <String, Object?>{
              'key': 'matching',
              'label': null,
              'questions': 1,
              'accuracy_percent': '50.0',
            },
          ],
          'by_subject': <Object?>[],
          'recent': <Object?>[],
        }),
        _ => throw StateError('Unexpected request to ${request.uri}'),
      },
    );

    expect(find.text('No progress yet'), findsOneWidget); // signed out: nothing invented
    await signIn(tester);
    await tester.tap(find.text('Progress'));
    await tester.pumpAndSettle();

    expect(find.text('Accuracy: 60.0%'), findsOneWidget);
    expect(find.text('Matching'), findsOneWidget);
    expect(find.text('50.0%'), findsOneWidget);

    expect(find.text('2-day study streak'), findsOneWidget);
    expect(find.text('Review your mistakes'), findsOneWidget);
    expect(find.text('1 question is due for review.'), findsOneWidget);
    expect(find.text('Practise Multiple choice'), findsOneWidget);
    expect(find.text('20.0% accuracy over 5 questions.'), findsOneWidget);

    await tester.ensureVisible(find.text('Start').first);
    await tester.tap(find.text('Start').first);
    await tester.pumpAndSettle();
    expect(started, <String, Object?>{
      'mode': 'practice',
      'question_count': 1,
      'review_only': true,
    });
  });
}
