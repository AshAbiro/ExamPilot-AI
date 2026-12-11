import '../../../core/localization/l10n.dart';
import '../domain/attempt.dart';

const List<String> attemptModes = <String>['practice', 'timed', 'mock', 'diagnostic'];

String attemptModeLabel(AppLocalizations l10n, String mode) => switch (mode) {
  'practice' => l10n.practiceModePractice,
  'timed' => l10n.practiceModeTimed,
  'mock' => l10n.practiceModeMock,
  'diagnostic' => l10n.practiceModeDiagnostic,
  _ => mode,
};

String attemptModeHelp(AppLocalizations l10n, String mode) => switch (mode) {
  'practice' => l10n.practiceModeHelpPractice,
  'timed' || 'mock' => l10n.practiceModeHelpTimed,
  _ => l10n.practiceModeHelpDiagnostic,
};

/// "Submitted · Score: 3.00 of 5" or "In progress · 1 of 5 answered".
String attemptStatusLine(AppLocalizations l10n, AttemptSummary attempt) {
  final score = attempt.scorePoints;
  if (attempt.isSubmitted && score != null) {
    return '${l10n.attemptStatusSubmitted} · ${l10n.attemptScore(score, attempt.maxPoints)}';
  }
  return '${l10n.attemptStatusInProgress} · '
      '${l10n.attemptAnswered(attempt.answeredCount, attempt.questionCount)}';
}

String verdictLabel(AppLocalizations l10n, String value) => switch (value) {
  'true' => l10n.attemptAnswerTrue,
  'false' => l10n.attemptAnswerFalse,
  'yes' => l10n.attemptAnswerYes,
  'no' => l10n.attemptAnswerNo,
  'not_given' => l10n.attemptAnswerNotGiven,
  _ => value,
};

/// A readable answer key, e.g. "B", "A, C", "urban trees", "1 → A, 2 → B", "12.5 ± 0.05".
String formatAnswerKey(AppLocalizations l10n, Map<String, Object?> key) {
  final correct = key['correct'];
  if (correct is List<Object?>) {
    return correct.join(', ');
  }
  if (correct is String) {
    return verdictLabel(l10n, correct);
  }
  final accepted = key['accepted'];
  if (accepted is List<Object?>) {
    return accepted.join(' / ');
  }
  final pairs = key['pairs'];
  if (pairs is Map<String, Object?>) {
    return pairs.entries.map((entry) => '${entry.key} → ${entry.value}').join(', ');
  }
  final value = key['value'];
  if (value != null) {
    final tolerance = key['tolerance'];
    return tolerance == null || tolerance == '0' ? '$value' : '$value ± $tolerance';
  }
  return '';
}

String questionTypeLabel(AppLocalizations l10n, String type) => switch (type) {
  'multiple_choice' => l10n.questionTypeMultipleChoice,
  'multiple_select' => l10n.questionTypeMultipleSelect,
  'true_false_not_given' => l10n.questionTypeTrueFalseNotGiven,
  'yes_no_not_given' => l10n.questionTypeYesNoNotGiven,
  'short_answer' => l10n.questionTypeShortAnswer,
  'sentence_completion' => l10n.questionTypeSentenceCompletion,
  'matching' => l10n.questionTypeMatching,
  'numeric' => l10n.questionTypeNumeric,
  _ => type,
};
