import '../../../core/network/json_reader.dart';

/// Staff roles, weakest first (matches the server's `AdminRole`).
const List<String> staffRoles = <String>['viewer', 'reviewer', 'operator', 'admin'];

/// The holder of an administrative token, from `/api/v1/admin/me`.
class StaffIdentity {
  const StaffIdentity({required this.name, required this.role});

  factory StaffIdentity.fromJson(Object? json) {
    final r = JsonReader.from(json, 'staff identity');
    return StaffIdentity(name: r.string('name'), role: r.string('role'));
  }

  final String name;
  final String role;

  /// Whether this role includes [required]. The server checks this again.
  bool atLeast(String required) => staffRoles.indexOf(role) >= staffRoles.indexOf(required);
}

class StaffOption {
  const StaffOption({required this.key, required this.text});

  factory StaffOption.fromReader(JsonReader r) =>
      StaffOption(key: r.string('key'), text: r.string('text'));

  final String key;
  final String text;
}

/// A question as reviewers see it, answer key included.
class StaffQuestion {
  const StaffQuestion({
    required this.id,
    required this.questionType,
    required this.prompt,
    required this.options,
    required this.answerKey,
    required this.explanation,
    required this.origin,
    required this.aiModel,
    required this.createdBy,
  });

  factory StaffQuestion.fromReader(JsonReader r) {
    final key = r.raw('answer_spec');
    if (key is! Map<String, Object?>) {
      throw const FormatException('Expected an answer key object');
    }
    return StaffQuestion(
      id: r.string('id'),
      questionType: r.string('question_type'),
      prompt: r.string('prompt'),
      options: r.objectList('options', StaffOption.fromReader),
      answerKey: key,
      explanation: r.optionalString('explanation'),
      origin: r.string('origin'),
      aiModel: r.optionalString('ai_model'),
      createdBy: r.string('created_by'),
    );
  }

  final String id;
  final String questionType;
  final String prompt;
  final List<StaffOption> options;
  final Map<String, Object?> answerKey;
  final String? explanation;
  final String origin;
  final String? aiModel;
  final String createdBy;
}

/// Aggregate counts from `/api/v1/admin/analytics/overview`: real rows only.
class StaffOverview {
  const StaffOverview({
    required this.learnersTotal,
    required this.learnersDisabled,
    required this.learnersNew30Days,
    required this.learnersActive7Days,
    required this.learnersActive30Days,
    required this.attemptsStarted,
    required this.attemptsSubmitted,
    required this.attemptsAutoSubmitted,
    required this.accuracyPercent,
    required this.questionsByStatus,
  });

  factory StaffOverview.fromJson(Object? json) {
    final r = JsonReader.from(json, 'analytics overview');
    final byStatus = r.raw('questions_by_status');
    if (byStatus is! Map<String, Object?> || byStatus.values.any((v) => v is! int)) {
      throw const FormatException('Expected question counts by status');
    }
    return StaffOverview(
      learnersTotal: r.integer('learners_total'),
      learnersDisabled: r.integer('learners_disabled'),
      learnersNew30Days: r.integer('learners_new_30_days'),
      learnersActive7Days: r.integer('learners_active_7_days'),
      learnersActive30Days: r.integer('learners_active_30_days'),
      attemptsStarted: r.integer('attempts_started'),
      attemptsSubmitted: r.integer('attempts_submitted'),
      attemptsAutoSubmitted: r.integer('attempts_auto_submitted'),
      accuracyPercent: r.optionalString('accuracy_percent'),
      questionsByStatus: byStatus.map((key, value) => MapEntry(key, value! as int)),
    );
  }

  final int learnersTotal;
  final int learnersDisabled;
  final int learnersNew30Days;
  final int learnersActive7Days;
  final int learnersActive30Days;
  final int attemptsStarted;
  final int attemptsSubmitted;
  final int attemptsAutoSubmitted;
  final String? accuracyPercent;
  final Map<String, int> questionsByStatus;
}

class StaffLearner {
  const StaffLearner({
    required this.id,
    required this.email,
    required this.displayName,
    required this.status,
    required this.submittedAttempts,
  });

  factory StaffLearner.fromReader(JsonReader r) => StaffLearner(
    id: r.string('id'),
    email: r.string('email'),
    displayName: r.string('display_name'),
    status: r.string('status'),
    submittedAttempts: r.integer('submitted_attempts'),
  );

  final String id;
  final String email;
  final String displayName;
  final String status;
  final int submittedAttempts;

  bool get isDisabled => status == 'disabled';
}

/// A submitted writing response as reviewers see it: no learner identity.
class StaffWritingItem {
  const StaffWritingItem({
    required this.id,
    required this.taskTitle,
    required this.taskPrompt,
    required this.body,
    required this.wordCount,
  });

  factory StaffWritingItem.fromReader(JsonReader r) {
    final task = r.object('task');
    return StaffWritingItem(
      id: r.string('id'),
      taskTitle: task.string('title'),
      taskPrompt: task.string('prompt'),
      body: r.string('body'),
      wordCount: r.integer('word_count'),
    );
  }

  final String id;
  final String taskTitle;
  final String taskPrompt;
  final String body;
  final int wordCount;
}

/// A passage or writing task waiting for review. [text] is the passage body
/// or the task prompt.
class StaffContentItem {
  const StaffContentItem({
    required this.id,
    required this.title,
    required this.text,
    required this.origin,
    required this.createdBy,
  });

  factory StaffContentItem.passage(JsonReader r) => StaffContentItem(
    id: r.string('id'),
    title: r.string('title'),
    text: r.string('body'),
    origin: r.string('origin'),
    createdBy: r.string('created_by'),
  );

  factory StaffContentItem.writingTask(JsonReader r) => StaffContentItem(
    id: r.string('id'),
    title: r.string('title'),
    text: r.string('prompt'),
    origin: r.string('origin'),
    createdBy: r.string('created_by'),
  );

  final String id;
  final String title;
  final String text;
  final String origin;
  final String createdBy;
}

/// Which kind of content a [StaffContentItem] is; selects the API paths.
enum StaffContentKind {
  passage('/api/v1/admin/passages'),
  writingTask('/api/v1/admin/writing/tasks');

  const StaffContentKind(this.path);

  final String path;
}
