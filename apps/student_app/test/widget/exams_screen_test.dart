import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:student_app/core/routing/routes.dart';

import '../support/fake_http.dart';
import '../support/fixtures.dart';
import '../support/test_app.dart';

void main() {
  testWidgets('lists exams from the API', (tester) async {
    final adapter = await pumpTestApp(
      tester,
      initialLocation: AppRoutes.exams,
      handler: (request) => FakeResponse.json(
        200,
        pageJson(<Map<String, Object?>>[
          examSummaryJson(slug: 'alpha-test', name: 'Alpha Test'),
          examSummaryJson(
            slug: 'beta-test',
            name: 'Beta Admission',
            category: 'university_admission',
          ),
        ]),
      ),
    );

    expect(find.text('Alpha Test'), findsOneWidget);
    expect(find.text('Beta Admission'), findsOneWidget);
    expect(find.text('2 exams'), findsOneWidget);
    expect(adapter.requests.single.path, '/api/v1/exams');
    expect(adapter.requests.single.queryParameters['page'], '1');
  });

  testWidgets('search and category filters are sent to the API', (tester) async {
    final adapter = await pumpTestApp(
      tester,
      initialLocation: AppRoutes.exams,
      handler: (request) => FakeResponse.json(200, pageJson(<Map<String, Object?>>[])),
    );

    await tester.enterText(find.byType(TextField), ' ielts ');
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await tester.pumpAndSettle();
    expect(adapter.requests.last.queryParameters['q'], 'ielts');
    expect(find.text('No matching exams'), findsOneWidget);

    await tester.tap(find.text('University admission'));
    await tester.pumpAndSettle();
    expect(adapter.requests.last.queryParameters['category'], 'university_admission');
  });

  testWidgets('shows an empty state when the registry is empty', (tester) async {
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.exams,
      handler: (request) => FakeResponse.json(200, pageJson(<Map<String, Object?>>[])),
    );

    expect(find.text('No exams yet'), findsOneWidget);
  });

  testWidgets('shows a connection error with a working retry', (tester) async {
    var online = false;
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.exams,
      handler: (request) => online
          ? FakeResponse.json(
              200,
              pageJson(<Map<String, Object?>>[
                examSummaryJson(slug: 'alpha-test', name: 'Alpha Test'),
              ]),
            )
          : const FakeResponse.transportError(DioExceptionType.connectionError),
    );

    expect(find.text('Cannot reach the server'), findsOneWidget);

    online = true;
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.text('Alpha Test'), findsOneWidget);
  });

  testWidgets('loads more pages on request', (tester) async {
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.exams,
      size: desktopSize,
      handler: (request) {
        final page = int.parse(request.queryParameters['page'].toString());
        return FakeResponse.json(
          200,
          pageJson(
            <Map<String, Object?>>[examSummaryJson(slug: 'exam-$page', name: 'Exam page $page')],
            page: page,
            pageSize: 1,
            total: 2,
          ),
        );
      },
    );

    expect(find.text('Showing 1 of 2'), findsOneWidget);
    await tester.tap(find.text('Load more'));
    await tester.pumpAndSettle();
    expect(find.text('Exam page 2'), findsOneWidget);
    expect(find.text('Load more'), findsNothing);
  });

  testWidgets('exam detail shows verified format facts and sources', (tester) async {
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.examDetail('test-exam'),
      size: desktopSize,
      handler: (request) => FakeResponse.json(200, examDetailJson()),
    );

    expect(find.text('Test Exam'), findsOneWidget);
    expect(find.text('Part A'), findsOneWidget);
    expect(find.text('60 min · 40 questions'), findsOneWidget);
    expect(find.text('About half an hour'), findsOneWidget);
    expect(find.text('Fictional format page'), findsOneWidget);
    expect(find.textContaining('development registry data'), findsOneWidget);
  });

  testWidgets('exam detail without a verified format says so', (tester) async {
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.examDetail('test-exam'),
      handler: (request) => FakeResponse.json(200, examDetailJson()..['current_version'] = null),
    );

    expect(find.textContaining('has not been verified yet'), findsOneWidget);
  });

  testWidgets('unknown exams show the server not-found message', (tester) async {
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.examDetail('missing-exam'),
      handler: (request) => errorEnvelope(404, 'not_found', "Exam 'missing-exam' was not found"),
    );

    expect(find.text('Not found'), findsOneWidget);
    expect(find.text("Exam 'missing-exam' was not found"), findsOneWidget);
  });
}
