import '../../../core/network/json_reader.dart';

/// Client-side models mirroring the backend's `/api/v1/exams` schemas.
/// Enum-like fields stay strings so a newer server value never crashes the
/// app; unknown values are shown with a neutral label.

class PageResult<T> {
  const PageResult({
    required this.items,
    required this.page,
    required this.pageSize,
    required this.total,
    required this.totalPages,
  });

  factory PageResult.fromJson(Object? json, T Function(JsonReader reader) parseItem) {
    final reader = JsonReader.from(json, 'page');
    return PageResult<T>(
      items: reader.objectList('items', parseItem),
      page: reader.integer('page'),
      pageSize: reader.integer('page_size'),
      total: reader.integer('total'),
      totalPages: reader.integer('total_pages'),
    );
  }

  final List<T> items;
  final int page;
  final int pageSize;
  final int total;
  final int totalPages;

  bool get hasMore => page < totalPages;
}

class ExamSummary {
  const ExamSummary({
    required this.slug,
    required this.name,
    required this.shortName,
    required this.family,
    required this.providerName,
    required this.officialWebsite,
    required this.category,
    required this.supportedLanguages,
    required this.verificationStatus,
    required this.availabilityStatus,
    required this.recordOrigin,
  });

  factory ExamSummary.fromReader(JsonReader r) => ExamSummary(
    slug: r.string('slug'),
    name: r.string('name'),
    shortName: r.optionalString('short_name'),
    family: r.string('family'),
    providerName: r.string('provider_name'),
    officialWebsite: r.string('official_website'),
    category: r.string('category'),
    supportedLanguages: r.stringList('supported_languages'),
    verificationStatus: r.string('verification_status'),
    availabilityStatus: r.string('availability_status'),
    recordOrigin: r.string('record_origin'),
  );

  final String slug;
  final String name;
  final String? shortName;
  final String family;
  final String providerName;
  final String officialWebsite;
  final String category;
  final List<String> supportedLanguages;
  final String verificationStatus;
  final String availabilityStatus;
  final String recordOrigin;

  bool get isDevelopmentSeed => recordOrigin == 'development_seed';
}

class SubjectInfo {
  const SubjectInfo({required this.slug, required this.name, required this.nameBn});

  factory SubjectInfo.fromReader(JsonReader r) => SubjectInfo(
    slug: r.string('slug'),
    name: r.string('name'),
    nameBn: r.optionalString('name_bn'),
  );

  final String slug;
  final String name;
  final String? nameBn;

  String displayName(String languageCode) =>
      languageCode == 'bn' && nameBn != null ? nameBn! : name;
}

class SourceReference {
  const SourceReference({required this.title, required this.url, required this.retrievedOn});

  factory SourceReference.fromReader(JsonReader r) => SourceReference(
    title: r.string('title'),
    url: r.string('url'),
    retrievedOn: r.string('retrieved_on'),
  );

  final String title;
  final String url;

  /// ISO date (YYYY-MM-DD) as sent by the server.
  final String retrievedOn;
}

class ExamSection {
  const ExamSection({
    required this.slug,
    required this.name,
    required this.position,
    required this.durationMinutes,
    required this.durationNotes,
    required this.questionCount,
    required this.description,
    required this.verificationStatus,
    required this.sourceUrl,
  });

  factory ExamSection.fromReader(JsonReader r) => ExamSection(
    slug: r.string('slug'),
    name: r.string('name'),
    position: r.integer('position'),
    durationMinutes: r.optionalInteger('duration_minutes'),
    durationNotes: r.optionalString('duration_notes'),
    questionCount: r.optionalInteger('question_count'),
    description: r.optionalString('description'),
    verificationStatus: r.string('verification_status'),
    sourceUrl: r.optionalString('source_url'),
  );

  final String slug;
  final String name;
  final int position;
  final int? durationMinutes;
  final String? durationNotes;
  final int? questionCount;
  final String? description;
  final String verificationStatus;
  final String? sourceUrl;
}

class ExamVersion {
  const ExamVersion({
    required this.versionLabel,
    required this.isCurrent,
    required this.verificationStatus,
    required this.sourceUrl,
    required this.notes,
    required this.sections,
  });

  factory ExamVersion.fromReader(JsonReader r) {
    final sections = r.objectList('sections', ExamSection.fromReader)
      ..sort((a, b) => a.position.compareTo(b.position));
    return ExamVersion(
      versionLabel: r.string('version_label'),
      isCurrent: r.boolean('is_current'),
      verificationStatus: r.string('verification_status'),
      sourceUrl: r.optionalString('source_url'),
      notes: r.optionalString('notes'),
      sections: sections,
    );
  }

  final String versionLabel;
  final bool isCurrent;
  final String verificationStatus;
  final String? sourceUrl;
  final String? notes;
  final List<ExamSection> sections;
}

class ExamDetail {
  const ExamDetail({
    required this.summary,
    required this.description,
    required this.verificationNotes,
    required this.sourceReferences,
    required this.subjects,
    required this.currentVersion,
  });

  factory ExamDetail.fromJson(Object? json) {
    final r = JsonReader.from(json, 'exam');
    final current = r.optionalObject('current_version');
    return ExamDetail(
      summary: ExamSummary.fromReader(r),
      description: r.optionalString('description'),
      verificationNotes: r.optionalString('verification_notes'),
      sourceReferences: r.objectList('source_references', SourceReference.fromReader),
      subjects: r.objectList('subjects', SubjectInfo.fromReader),
      currentVersion: current == null ? null : ExamVersion.fromReader(current),
    );
  }

  final ExamSummary summary;
  final String? description;
  final String? verificationNotes;
  final List<SourceReference> sourceReferences;
  final List<SubjectInfo> subjects;
  final ExamVersion? currentVersion;
}

/// Exam categories the list screen offers as filters (backend enum values).
const List<String> examCategoryFilters = <String>['language_proficiency', 'university_admission'];
