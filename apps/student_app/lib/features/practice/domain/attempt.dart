import '../../../core/network/json_reader.dart';

/// Client models for `/api/v1/attempts`. Scores are decimal strings from the
/// server; the app shows them as given and never computes scores itself.

class AttemptSummary {
  const AttemptSummary({
    required this.id,
    required this.mode,
    required this.status,
    required this.questionCount,
    required this.maxPoints,
    required this.answeredCount,
    required this.startedAt,
    required this.deadlineAt,
    required this.submittedAt,
    required this.autoSubmitted,
    required this.scorePoints,
    required this.correctCount,
    required this.scoreNotice,
  });

  factory AttemptSummary.fromReader(JsonReader r) => AttemptSummary(
    id: r.string('id'),
    mode: r.string('mode'),
    status: r.string('status'),
    questionCount: r.integer('question_count'),
    maxPoints: r.integer('max_points'),
    answeredCount: r.integer('answered_count'),
    startedAt: _date(r.string('started_at')),
    deadlineAt: _optionalDate(r.optionalString('deadline_at')),
    submittedAt: _optionalDate(r.optionalString('submitted_at')),
    autoSubmitted: r.boolean('auto_submitted'),
    scorePoints: r.optionalString('score_points'),
    correctCount: r.optionalInteger('correct_count'),
    scoreNotice: r.string('score_notice'),
  );

  final String id;
  final String mode;
  final String status;
  final int questionCount;
  final int maxPoints;
  final int answeredCount;
  final DateTime startedAt;
  final DateTime? deadlineAt;
  final DateTime? submittedAt;
  final bool autoSubmitted;
  final String? scorePoints;
  final int? correctCount;
  final String scoreNotice;

  bool get isSubmitted => status == 'submitted';
}

class AttemptOption {
  const AttemptOption({required this.key, required this.text});

  factory AttemptOption.fromReader(JsonReader r) =>
      AttemptOption(key: r.string('key'), text: r.string('text'));

  final String key;
  final String text;
}

class AttemptPassage {
  const AttemptPassage({
    required this.id,
    required this.title,
    required this.body,
    required this.origin,
  });

  factory AttemptPassage.fromReader(JsonReader r) => AttemptPassage(
    id: r.string('id'),
    title: r.string('title'),
    body: r.string('body'),
    origin: r.string('origin'),
  );

  final String id;
  final String title;
  final String body;
  final String origin;
}

class ItemFeedback {
  const ItemFeedback({
    required this.scoreFraction,
    required this.pointsAwarded,
    required this.correct,
    required this.answerKey,
    required this.explanation,
  });

  factory ItemFeedback.fromReader(JsonReader r) => ItemFeedback(
    scoreFraction: r.string('score_fraction'),
    pointsAwarded: r.string('points_awarded'),
    correct: r.boolean('correct'),
    answerKey: r.rawObject('answer_key'),
    explanation: r.optionalString('explanation'),
  );

  final String scoreFraction;
  final String pointsAwarded;
  final bool correct;
  final Map<String, Object?> answerKey;
  final String? explanation;
}

class AttemptItem {
  const AttemptItem({
    required this.position,
    required this.questionType,
    required this.prompt,
    required this.options,
    required this.matchItems,
    required this.points,
    required this.origin,
    required this.passageId,
    required this.response,
    required this.locked,
    required this.feedback,
  });

  factory AttemptItem.fromReader(JsonReader r) {
    final feedback = r.optionalObject('feedback');
    return AttemptItem(
      position: r.integer('position'),
      questionType: r.string('question_type'),
      prompt: r.string('prompt'),
      options: r.objectList('options', AttemptOption.fromReader),
      matchItems: r.stringList('match_items'),
      points: r.integer('points'),
      origin: r.string('origin'),
      passageId: r.optionalString('passage_id'),
      response: r.raw('response'),
      locked: r.boolean('locked'),
      feedback: feedback == null ? null : ItemFeedback.fromReader(feedback),
    );
  }

  final int position;
  final String questionType;
  final String prompt;
  final List<AttemptOption> options;
  final List<String> matchItems;
  final int points;
  final String origin;
  final String? passageId;
  final Object? response;
  final bool locked;
  final ItemFeedback? feedback;

  bool get isAnswered => response != null;
}

class AttemptDetail {
  const AttemptDetail({required this.summary, required this.passages, required this.items});

  factory AttemptDetail.fromJson(Object? json) {
    final r = JsonReader.from(json, 'attempt');
    return AttemptDetail(
      summary: AttemptSummary.fromReader(r),
      passages: r.objectList('passages', AttemptPassage.fromReader),
      items: r.objectList('items', AttemptItem.fromReader),
    );
  }

  final AttemptSummary summary;
  final List<AttemptPassage> passages;
  final List<AttemptItem> items;

  AttemptDetail withItem(AttemptItem item) => AttemptDetail(
    summary: summary,
    passages: passages,
    items: <AttemptItem>[for (final i in items) i.position == item.position ? item : i],
  );
}

DateTime _date(String value) {
  final parsed = DateTime.tryParse(value);
  if (parsed == null) {
    throw FormatException('Invalid date "$value"');
  }
  return parsed;
}

DateTime? _optionalDate(String? value) => value == null ? null : _date(value);
