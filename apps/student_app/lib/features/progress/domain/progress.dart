import '../../../core/network/json_reader.dart';

/// Results from the learner's submitted attempts, as computed by the server.
/// Percentages are decimal strings (e.g. "60.0"); null means nothing to measure.
class AccuracyRow {
  const AccuracyRow({
    required this.key,
    required this.label,
    required this.questions,
    required this.accuracyPercent,
  });

  factory AccuracyRow.fromReader(JsonReader r) => AccuracyRow(
    key: r.string('key'),
    label: r.optionalString('label'),
    questions: r.integer('questions'),
    accuracyPercent: r.optionalString('accuracy_percent'),
  );

  final String key;
  final String? label;
  final int questions;
  final String? accuracyPercent;
}

class RecentResult {
  const RecentResult({required this.id, required this.mode, required this.scorePercent});

  factory RecentResult.fromReader(JsonReader r) => RecentResult(
    id: r.string('id'),
    mode: r.string('mode'),
    scorePercent: r.optionalString('score_percent'),
  );

  final String id;
  final String mode;
  final String? scorePercent;
}

class Progress {
  const Progress({
    required this.submittedAttempts,
    required this.answeredQuestions,
    required this.accuracyPercent,
    required this.byQuestionType,
    required this.bySubject,
    required this.recent,
  });

  factory Progress.fromJson(Object? json) {
    final r = JsonReader.from(json, 'progress');
    return Progress(
      submittedAttempts: r.integer('submitted_attempts'),
      answeredQuestions: r.integer('answered_questions'),
      accuracyPercent: r.optionalString('accuracy_percent'),
      byQuestionType: r.objectList('by_question_type', AccuracyRow.fromReader),
      bySubject: r.objectList('by_subject', AccuracyRow.fromReader),
      recent: r.objectList('recent', RecentResult.fromReader),
    );
  }

  final int submittedAttempts;
  final int answeredQuestions;
  final String? accuracyPercent;
  final List<AccuracyRow> byQuestionType;
  final List<AccuracyRow> bySubject;
  final List<RecentResult> recent;
}
