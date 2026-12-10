import 'package:flutter_test/flutter_test.dart';
import 'package:student_app/core/errors/failures.dart';
import 'package:student_app/features/backend_status/application/server_status.dart';
import 'package:student_app/features/exams/domain/exam.dart';

import '../support/fixtures.dart';

void main() {
  test('parses a page of exam summaries', () {
    final page = PageResult<ExamSummary>.fromJson(
      pageJson(<Map<String, Object?>>[examSummaryJson(slug: 'a-exam', name: 'A Exam')], total: 21),
      ExamSummary.fromReader,
    );

    expect(page.items.single.slug, 'a-exam');
    expect(page.items.single.isDevelopmentSeed, isTrue);
    expect(page.total, 21);
    expect(page.totalPages, 2);
    expect(page.hasMore, isTrue);
  });

  test('parses exam detail and orders sections by position', () {
    final exam = ExamDetail.fromJson(examDetailJson());

    expect(exam.summary.shortName, 'TE');
    expect(exam.currentVersion!.sections.map((s) => s.slug), <String>['part-a', 'part-b']);
    expect(exam.currentVersion!.sections.first.questionCount, 40);
    expect(exam.subjects.single.displayName('bn'), 'ইংরেজি');
    expect(exam.subjects.single.displayName('en'), 'English');
    expect(exam.sourceReferences.single.retrievedOn, '2026-12-10');
  });

  test('a missing current version is allowed (format not verified)', () {
    final json = examDetailJson()..['current_version'] = null;

    expect(ExamDetail.fromJson(json).currentVersion, isNull);
  });

  test('malformed responses become InvalidResponseFailure, not crashes', () {
    final broken = examDetailJson()..['name'] = 42;

    final result = parseResult<ExamDetail>(Success<Object?>(broken), ExamDetail.fromJson);

    expect(result, isA<Failure<ExamDetail>>());
    expect((result as Failure<ExamDetail>).failure, isA<InvalidResponseFailure>());
    expect(
      parseResult<ExamDetail>(const Success<Object?>(<Object?>[]), ExamDetail.fromJson),
      isA<Failure<ExamDetail>>(),
    );
  });

  test('parses readiness responses', () {
    final ready = ServerStatus.fromReadiness(
      readinessJson(),
      apiVersion: 'v1',
      appVersion: '0.1.0',
    );
    final notReady = ServerStatus.fromReadiness(readinessJson(ready: false));

    expect(ready.ready, isTrue);
    expect(ready.checks.map((c) => c.name), <String>['database', 'migrations']);
    expect(notReady.ready, isFalse);
    expect(notReady.checks.first.ok, isFalse);
    expect(
      () => ServerStatus.fromReadiness(<String, Object?>{
        'status': 'maybe',
        'checks': <String, Object?>{},
      }),
      throwsFormatException,
    );
  });
}
