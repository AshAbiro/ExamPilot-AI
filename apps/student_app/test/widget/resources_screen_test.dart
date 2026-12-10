import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:student_app/core/routing/routes.dart';

import '../support/fake_http.dart';
import '../support/fixtures.dart';
import '../support/test_app.dart';

void main() {
  testWidgets('empty resource list explains why and links to sources', (tester) async {
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.resources,
      handler: (request) => FakeResponse.json(200, pageJson(<Map<String, Object?>>[])),
    );

    expect(find.text('No approved resources yet'), findsOneWidget);
    expect(find.text('Open the sources directory'), findsOneWidget);
  });

  testWidgets('lists approved resources and sends filters', (tester) async {
    final adapter = await pumpTestApp(
      tester,
      initialLocation: AppRoutes.resources,
      handler: (request) =>
          FakeResponse.json(200, pageJson(<Map<String, Object?>>[resourceSummaryJson()])),
    );

    expect(find.text('IELTS Academic test format'), findsOneWidget);
    expect(adapter.requests.single.path, '/api/v1/resources');

    await tester.enterText(find.byType(TextField), ' format ');
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await tester.pumpAndSettle();
    expect(adapter.requests.last.queryParameters['q'], 'format');

    // The filter chips scroll horizontally; on a phone this one starts off-screen.
    await tester.ensureVisible(find.text('Syllabus'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Syllabus'));
    await tester.pumpAndSettle();
    expect(adapter.requests.last.queryParameters['category'], 'syllabus');
  });

  testWidgets('resource detail shows rights without claiming permission', (tester) async {
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.resourceDetail('00000000-0000-4000-8000-000000000001'),
      handler: (request) => FakeResponse.json(200, <String, Object?>{
        ...resourceSummaryJson(),
        'license': null,
        'subject_slug': null,
        'exam_version_label': null,
        'curriculum_version': null,
        'content_checksum': null,
        'public_question_bank_eligible': false,
        'created_at': '2026-12-10T09:00:00Z',
        'updated_at': '2026-12-10T09:00:00Z',
      }),
    );

    expect(find.text('Usage rights'), findsOneWidget);
    expect(find.text('Not allowed'), findsOneWidget); // redistribution
    expect(find.text('Unknown'), findsNWidgets(2)); // commercial use, AI training
  });

  testWidgets('source directory labels unreviewed entries honestly', (tester) async {
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.sources,
      handler: (request) =>
          FakeResponse.json(200, pageJson(<Map<String, Object?>>[sourceSummaryJson()])),
    );

    expect(find.text('IELTS official website'), findsOneWidget);
    expect(find.text('Not yet reviewed'), findsOneWidget);
  });

  testWidgets('source detail hides the resources button when none is approved', (tester) async {
    await pumpTestApp(
      tester,
      initialLocation: AppRoutes.sourceDetail('ielts-official'),
      handler: (request) => FakeResponse.json(200, sourceDetailJson()),
    );

    expect(find.text('No approved resources from this source yet'), findsOneWidget);
    expect(find.text('Show its resources'), findsNothing);
  });
}
