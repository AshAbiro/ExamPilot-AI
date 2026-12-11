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

Map<String, Object?> _task() => <String, Object?>{
  'id': 'task-1',
  'title': 'Public transport',
  'prompt': 'Should cities make public transport free?',
  'min_words': 250,
  'suggested_minutes': 40,
  'language': 'en',
  'origin': 'original',
};

Map<String, Object?> _response({
  String status = 'draft',
  String body = '',
  int words = 0,
  Map<String, Object?>? feedback,
}) => <String, Object?>{
  'id': 'w-1',
  'task': _task(),
  'status': status,
  'body': body,
  'word_count': words,
  'started_at': '2026-12-11T08:00:00Z',
  'submitted_at': status == 'submitted' ? '2026-12-11T08:30:00Z' : null,
  'updated_at': '2026-12-11T08:30:00Z',
  'feedback': feedback,
  'feedback_notice': 'Feedback from an ExamPilot reviewer.',
};

void main() {
  testWidgets('a learner writes, saves and submits a response', (tester) async {
    final sent = <String>[];
    var current = _response();
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.practice,
      handler: (request) {
        final path = request.uri.path;
        sent.add('${request.method} $path');
        return switch ((request.method, path)) {
          (_, '/api/v1/auth/login') => FakeResponse.json(200, tokenJson()),
          (_, '/api/v1/attempts') => FakeResponse.json(200, pageJson(<Map<String, Object?>>[])),
          (_, '/api/v1/writing/tasks') => FakeResponse.json(
            200,
            pageJson(<Map<String, Object?>>[_task()]),
          ),
          ('GET', '/api/v1/writing/submissions') => FakeResponse.json(
            200,
            pageJson(<Map<String, Object?>>[]),
          ),
          ('POST', '/api/v1/writing/submissions') => FakeResponse.json(201, current),
          ('GET', '/api/v1/writing/submissions/w-1') => FakeResponse.json(200, current),
          ('PUT', '/api/v1/writing/submissions/w-1') => () {
            final body = requestBody(request)['body']! as String;
            current = _response(body: body, words: 4);
            return FakeResponse.json(200, current);
          }(),
          ('POST', '/api/v1/writing/submissions/w-1/submit') => () {
            current = _response(status: 'submitted', body: current['body']! as String, words: 4);
            return FakeResponse.json(200, current);
          }(),
          _ => throw StateError('Unexpected request to ${request.uri}'),
        };
      },
    );
    await signIn(tester);
    final open = find.text('Open writing practice');
    await tester.ensureVisible(open);
    await tester.tap(open);
    await tester.pumpAndSettle();

    expect(find.text('Public transport'), findsOneWidget);
    expect(find.text('Aim for at least 250 words'), findsOneWidget);
    expect(find.text('You have not started a response yet.'), findsOneWidget);

    await tester.tap(find.text('Start writing'));
    await tester.pumpAndSettle();
    expect(find.text('0 words'), findsOneWidget);

    await tester.enterText(find.byType(TextField), 'Free buses help everyone.');
    await tester.pump();
    expect(find.text('4 words'), findsOneWidget);

    await tester.tap(find.text('Submit'));
    await tester.pumpAndSettle();
    expect(find.text('Submit this response?'), findsOneWidget);
    await tester.tap(find.widgetWithText(FilledButton, 'Submit').last);
    await tester.pumpAndSettle();

    expect(sent, contains('PUT /api/v1/writing/submissions/w-1'));
    expect(sent, contains('POST /api/v1/writing/submissions/w-1/submit'));
    expect(find.text('A reviewer has not given feedback yet.'), findsOneWidget);
    expect(find.byType(TextField), findsNothing); // submitted text is read-only
  });

  testWidgets('reviewer feedback is shown with the estimate notice', (tester) async {
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.practice,
      handler: (request) => switch (request.uri.path) {
        '/api/v1/auth/login' => FakeResponse.json(200, tokenJson()),
        '/api/v1/attempts' => FakeResponse.json(200, pageJson(<Map<String, Object?>>[])),
        '/api/v1/writing/submissions/w-1' => FakeResponse.json(
          200,
          _response(
            status: 'submitted',
            body: 'Free buses help everyone.',
            words: 4,
            feedback: <String, Object?>{
              'created_at': '2026-12-11T09:00:00Z',
              'overall': 'Clear position.',
              'comments': <String, Object?>{'organisation': 'One idea per paragraph.'},
              'estimated_band': '6.5',
            },
          ),
        ),
        _ => throw StateError('Unexpected request to ${request.uri}'),
      },
    );
    await signIn(tester);
    unawaited(
      tester.element(find.byType(Scaffold).first).push<void>(AppRoutes.writingResponse('w-1')),
    );
    await tester.pumpAndSettle();

    expect(find.text("Reviewer's estimated band: 6.5"), findsOneWidget);
    expect(find.text('Clear position.'), findsOneWidget);
    expect(find.text('Organisation'), findsOneWidget);
    expect(find.text('One idea per paragraph.'), findsOneWidget);
    expect(find.textContaining('not an official exam score'), findsOneWidget);
  });
}
