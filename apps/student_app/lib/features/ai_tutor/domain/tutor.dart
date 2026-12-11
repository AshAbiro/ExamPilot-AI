import '../../../core/network/json_reader.dart';

/// From `/api/v1/tutor/status`: whether the server has an AI service
/// connected, and how many explanations the learner has used today.
class TutorStatus {
  const TutorStatus({required this.available, required this.dailyLimit, required this.usedToday});

  factory TutorStatus.fromJson(Object? json) {
    final r = JsonReader.from(json, 'tutor status');
    return TutorStatus(
      available: r.boolean('available'),
      dailyLimit: r.integer('daily_limit'),
      usedToday: r.integer('used_today'),
    );
  }

  final bool available;
  final int dailyLimit;
  final int usedToday;
}

/// One explanation. [notice] is the server's label for AI-generated help.
class TutorAnswer {
  const TutorAnswer({
    required this.text,
    required this.notice,
    required this.dailyLimit,
    required this.usedToday,
  });

  factory TutorAnswer.fromJson(Object? json) {
    final r = JsonReader.from(json, 'tutor answer');
    return TutorAnswer(
      text: r.string('text'),
      notice: r.string('notice'),
      dailyLimit: r.integer('daily_limit'),
      usedToday: r.integer('used_today'),
    );
  }

  final String text;
  final String notice;
  final int dailyLimit;
  final int usedToday;
}
