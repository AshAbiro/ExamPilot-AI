import '../../../core/network/json_reader.dart';

/// Client-side models for `/api/v1/resources` and `/api/v1/sources`.
///
/// The server only returns resources that a reviewer approved for public
/// display, and only descriptive source metadata. Enum-like fields stay
/// strings so a newer server value never crashes the app.

class ResourceSummary {
  const ResourceSummary({
    required this.id,
    required this.title,
    required this.description,
    required this.sourceSlug,
    required this.sourceName,
    required this.sourceOrganization,
    required this.url,
    required this.category,
    required this.examCodes,
    required this.language,
    required this.publicationDate,
    required this.verificationStatus,
    required this.commercialUseStatus,
    required this.redistributionStatus,
    required this.aiTrainingStatus,
  });

  factory ResourceSummary.fromReader(JsonReader r) {
    final source = r.optionalObject('source');
    if (source == null) {
      throw const FormatException('resource.source is missing');
    }
    return ResourceSummary(
      id: r.string('id'),
      title: r.string('title'),
      description: r.optionalString('description'),
      sourceSlug: source.string('slug'),
      sourceName: source.string('name'),
      sourceOrganization: source.string('organization'),
      url: r.string('source_url'),
      category: r.string('resource_category'),
      examCodes: r.stringList('exam_codes'),
      language: r.string('language'),
      publicationDate: r.optionalString('publication_date'),
      verificationStatus: r.string('verification_status'),
      commercialUseStatus: r.string('commercial_use_status'),
      redistributionStatus: r.string('redistribution_status'),
      aiTrainingStatus: r.string('ai_training_status'),
    );
  }

  final String id;
  final String title;
  final String? description;
  final String sourceSlug;
  final String sourceName;
  final String sourceOrganization;
  final String url;
  final String category;
  final List<String> examCodes;
  final String language;

  /// ISO date (YYYY-MM-DD) or null when the publisher gives none.
  final String? publicationDate;
  final String verificationStatus;
  final String commercialUseStatus;
  final String redistributionStatus;
  final String aiTrainingStatus;
}

class ResourceDetail {
  const ResourceDetail({required this.summary, required this.licenseName});

  factory ResourceDetail.fromJson(Object? json) {
    final r = JsonReader.from(json, 'resource');
    final license = r.optionalObject('license');
    return ResourceDetail(
      summary: ResourceSummary.fromReader(r),
      licenseName: license?.string('name'),
    );
  }

  final ResourceSummary summary;
  final String? licenseName;
}

class SourceSummary {
  const SourceSummary({
    required this.slug,
    required this.name,
    required this.organization,
    required this.baseUrl,
    required this.category,
    required this.authorityLevel,
    required this.examCodes,
    required this.languages,
    required this.country,
    required this.linkCheckStatus,
    required this.reviewStatus,
  });

  factory SourceSummary.fromReader(JsonReader r) => SourceSummary(
    slug: r.string('slug'),
    name: r.string('name'),
    organization: r.string('organization'),
    baseUrl: r.string('base_url'),
    category: r.string('category'),
    authorityLevel: r.string('authority_level'),
    examCodes: r.stringList('exam_codes'),
    languages: r.stringList('languages'),
    country: r.optionalString('country'),
    linkCheckStatus: r.string('link_check_status'),
    reviewStatus: r.string('review_status'),
  );

  final String slug;
  final String name;
  final String organization;
  final String baseUrl;
  final String category;
  final String authorityLevel;
  final List<String> examCodes;
  final List<String> languages;
  final String? country;
  final String linkCheckStatus;
  final String reviewStatus;

  bool get isReviewed => reviewStatus == 'approved';
}

class SourceDetail {
  const SourceDetail({
    required this.summary,
    required this.description,
    required this.termsUrl,
    required this.licensingUrl,
    required this.licensingNotes,
    required this.publicResourceCount,
  });

  factory SourceDetail.fromJson(Object? json) {
    final r = JsonReader.from(json, 'source');
    return SourceDetail(
      summary: SourceSummary.fromReader(r),
      description: r.optionalString('description'),
      termsUrl: r.optionalString('terms_url'),
      licensingUrl: r.optionalString('licensing_url'),
      licensingNotes: r.optionalString('licensing_notes'),
      publicResourceCount: r.integer('public_resource_count'),
    );
  }

  final SourceSummary summary;
  final String? description;
  final String? termsUrl;
  final String? licensingUrl;
  final String? licensingNotes;
  final int publicResourceCount;
}
