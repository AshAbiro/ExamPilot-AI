import '../../../core/network/json_reader.dart';

/// The learner's own study settings from `/api/v1/me`. Every field is optional.
class LearnerProfile {
  const LearnerProfile({
    required this.targetExamSlug,
    required this.targetExamDate,
    required this.targetBand,
    required this.currentLevel,
    required this.dailyStudyMinutes,
  });

  factory LearnerProfile.fromReader(JsonReader r) {
    final date = r.optionalString('target_exam_date');
    return LearnerProfile(
      targetExamSlug: r.optionalString('target_exam_slug'),
      targetExamDate: date == null ? null : DateTime.parse(date),
      targetBand: r.optionalString('target_band'),
      currentLevel: r.string('current_level'),
      dailyStudyMinutes: r.optionalInteger('daily_study_minutes'),
    );
  }

  final String? targetExamSlug;
  final DateTime? targetExamDate;
  final String? targetBand;
  final String currentLevel;
  final int? dailyStudyMinutes;
}

class AccountInfo {
  const AccountInfo({required this.email, required this.displayName, required this.profile});

  factory AccountInfo.fromJson(Object? json) {
    final r = JsonReader.from(json, 'account');
    final user = r.object('user');
    return AccountInfo(
      email: user.string('email'),
      displayName: user.string('display_name'),
      profile: LearnerProfile.fromReader(r.object('profile')),
    );
  }

  final String email;
  final String displayName;
  final LearnerProfile profile;
}

/// `2026-12-11` for the server's date fields.
String isoDate(DateTime date) =>
    '${date.year.toString().padLeft(4, '0')}-'
    '${date.month.toString().padLeft(2, '0')}-'
    '${date.day.toString().padLeft(2, '0')}';
