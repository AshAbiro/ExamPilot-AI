import '../../../core/network/json_reader.dart';

/// A reviewed writing task. Word and time targets are set by the task's author.
class WritingTask {
  const WritingTask({
    required this.id,
    required this.title,
    required this.prompt,
    required this.minWords,
    required this.suggestedMinutes,
    required this.origin,
  });

  factory WritingTask.fromReader(JsonReader r) => WritingTask(
    id: r.string('id'),
    title: r.string('title'),
    prompt: r.string('prompt'),
    minWords: r.optionalInteger('min_words'),
    suggestedMinutes: r.optionalInteger('suggested_minutes'),
    origin: r.string('origin'),
  );

  final String id;
  final String title;
  final String prompt;
  final int? minWords;
  final int? suggestedMinutes;
  final String origin;
}

/// Feedback written by a human reviewer. [estimatedBand] is their estimate.
class WritingFeedback {
  const WritingFeedback({
    required this.overall,
    required this.comments,
    required this.estimatedBand,
  });

  factory WritingFeedback.fromReader(JsonReader r) => WritingFeedback(
    overall: r.string('overall'),
    comments: <String, String>{
      for (final entry in r.rawObject('comments').entries)
        if (entry.value case final String text) entry.key: text,
    },
    estimatedBand: r.optionalString('estimated_band'),
  );

  final String overall;
  final Map<String, String> comments;
  final String? estimatedBand;
}

class WritingSubmission {
  const WritingSubmission({
    required this.id,
    required this.task,
    required this.status,
    required this.body,
    required this.wordCount,
    required this.submittedAt,
    required this.feedback,
    required this.feedbackNotice,
  });

  factory WritingSubmission.fromJson(Object? json) =>
      WritingSubmission.fromReader(JsonReader.from(json, 'writing response'));

  factory WritingSubmission.fromReader(JsonReader r) {
    final submitted = r.optionalString('submitted_at');
    final feedback = r.optionalObject('feedback');
    return WritingSubmission(
      id: r.string('id'),
      task: WritingTask.fromReader(r.object('task')),
      status: r.string('status'),
      body: r.string('body'),
      wordCount: r.integer('word_count'),
      submittedAt: submitted == null ? null : DateTime.parse(submitted).toLocal(),
      feedback: feedback == null ? null : WritingFeedback.fromReader(feedback),
      feedbackNotice: r.string('feedback_notice'),
    );
  }

  final String id;
  final WritingTask task;
  final String status;
  final String body;
  final int wordCount;
  final DateTime? submittedAt;
  final WritingFeedback? feedback;
  final String feedbackNotice;

  bool get isSubmitted => status == 'submitted';
}
