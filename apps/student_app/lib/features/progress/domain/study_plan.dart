import '../../../core/network/json_reader.dart';

/// A next step from `/api/v1/me/study-plan`. [kind] is why it is suggested:
/// `review`, `weak_question_type`, `weak_subject` or `diagnostic`.
class PlanRecommendation {
  const PlanRecommendation({
    required this.kind,
    required this.questionCount,
    this.key,
    this.label,
    this.accuracyPercent,
    this.questions,
  });

  factory PlanRecommendation.fromReader(JsonReader r) => PlanRecommendation(
    kind: r.string('kind'),
    questionCount: r.integer('question_count'),
    key: r.optionalString('key'),
    label: r.optionalString('label'),
    accuracyPercent: r.optionalString('accuracy_percent'),
    questions: r.optionalInteger('questions'),
  );

  final String kind;
  final int questionCount;
  final String? key;
  final String? label;
  final String? accuracyPercent;
  final int? questions;
}

/// The learner's plan, computed by the server from submitted attempts only.
class StudyPlan {
  const StudyPlan({
    required this.reviewDue,
    required this.reviewScheduled,
    required this.nextReviewAt,
    required this.answeredToday,
    required this.streakDays,
    required this.daysToExam,
    required this.recommendations,
  });

  factory StudyPlan.fromJson(Object? json) {
    final r = JsonReader.from(json, 'study plan');
    final next = r.optionalString('next_review_at');
    return StudyPlan(
      reviewDue: r.integer('review_due'),
      reviewScheduled: r.integer('review_scheduled'),
      nextReviewAt: next == null ? null : DateTime.parse(next).toLocal(),
      answeredToday: r.integer('answered_today'),
      streakDays: r.integer('streak_days'),
      daysToExam: r.optionalInteger('days_to_exam'),
      recommendations: r.objectList('recommendations', PlanRecommendation.fromReader),
    );
  }

  final int reviewDue;
  final int reviewScheduled;
  final DateTime? nextReviewAt;
  final int answeredToday;
  final int streakDays;
  final int? daysToExam;
  final List<PlanRecommendation> recommendations;
}
