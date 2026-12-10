// Response bodies shaped like the backend's public schemas
// (backend/app/schemas). They describe registry metadata only: no personal
// data and no exam questions.

Map<String, Object?> examSummaryJson({
  required String slug,
  required String name,
  String category = 'language_proficiency',
  String verification = 'partially_verified',
}) {
  return <String, Object?>{
    'slug': slug,
    'name': name,
    'short_name': null,
    'family': 'test-family',
    'provider_name': 'Test Provider',
    'official_website': 'https://example.org/',
    'category': category,
    'supported_languages': <String>['en'],
    'verification_status': verification,
    'availability_status': 'planned',
    'record_origin': 'development_seed',
  };
}

Map<String, Object?> pageJson(
  List<Map<String, Object?>> items, {
  int page = 1,
  int pageSize = 20,
  int? total,
}) {
  final count = total ?? items.length;
  return <String, Object?>{
    'items': items,
    'page': page,
    'page_size': pageSize,
    'total': count,
    'total_pages': count == 0 ? 0 : (count + pageSize - 1) ~/ pageSize,
  };
}

Map<String, Object?> examDetailJson() {
  return <String, Object?>{
    ...examSummaryJson(slug: 'test-exam', name: 'Test Exam'),
    'short_name': 'TE',
    'description': 'A fictional exam used in tests.',
    'verification_notes': 'Checked against a fictional source.',
    'source_references': <Object?>[
      <String, Object?>{
        'title': 'Fictional format page',
        'url': 'https://example.org/format',
        'retrieved_on': '2026-12-10',
      },
    ],
    'subjects': <Object?>[
      <String, Object?>{'slug': 'english', 'name': 'English', 'name_bn': 'ইংরেজি'},
    ],
    'current_version': <String, Object?>{
      'version_label': '2026',
      'is_current': true,
      'effective_from': null,
      'effective_to': null,
      'verification_status': 'partially_verified',
      'source_url': 'https://example.org/format',
      'notes': null,
      'sections': <Object?>[
        <String, Object?>{
          'slug': 'part-b',
          'name': 'Part B',
          'position': 2,
          'duration_minutes': null,
          'duration_notes': 'About half an hour',
          'question_count': null,
          'description': null,
          'verification_status': 'partially_verified',
          'source_url': null,
        },
        <String, Object?>{
          'slug': 'part-a',
          'name': 'Part A',
          'position': 1,
          'duration_minutes': 60,
          'duration_notes': null,
          'question_count': 40,
          'description': null,
          'verification_status': 'verified',
          'source_url': null,
        },
      ],
    },
    'versions': <Object?>[],
  };
}

Map<String, Object?> readinessJson({bool ready = true}) {
  return <String, Object?>{
    'status': ready ? 'ready' : 'not_ready',
    'checks': <String, Object?>{
      'database': <String, Object?>{'status': ready ? 'ok' : 'error', 'detail': null},
      'migrations': <String, Object?>{'status': 'ok', 'detail': null},
    },
  };
}

Map<String, Object?> versionJson() {
  return <String, Object?>{'api_version': 'v1', 'app_version': '0.1.0', 'git_sha': null};
}

Map<String, Object?> sourceSummaryJson({
  String slug = 'ielts-official',
  String name = 'IELTS official website',
  String category = 'english_proficiency',
  String reviewStatus = 'discovered',
}) => <String, Object?>{
  'slug': slug,
  'name': name,
  'organization': 'IELTS partners',
  'base_url': 'https://www.ielts.org',
  'source_type': 'official_exam_provider',
  'category': category,
  'authority_level': 'official_exam_body',
  'exam_codes': <String>['ielts-academic'],
  'subject_codes': <String>[],
  'languages': <String>['en'],
  'country': null,
  'link_check_status': 'reachable',
  'review_status': reviewStatus,
};

Map<String, Object?> sourceDetailJson({int publicResourceCount = 0}) => <String, Object?>{
  ...sourceSummaryJson(),
  'description': 'Official information about the IELTS test.',
  'geographic_relevance': <String>['global'],
  'terms_url': 'https://www.ielts.org/terms',
  'licensing_url': null,
  'licensing_notes': null,
  'public_resource_count': publicResourceCount,
};

Map<String, Object?> resourceSummaryJson({
  String id = '00000000-0000-4000-8000-000000000001',
  String title = 'IELTS Academic test format',
}) => <String, Object?>{
  'id': id,
  'title': title,
  'description': 'What each part of the test contains.',
  'source': <String, Object?>{
    'slug': 'ielts-official',
    'name': 'IELTS official website',
    'organization': 'IELTS partners',
    'source_type': 'official_exam_provider',
    'category': 'english_proficiency',
  },
  'source_url': 'https://www.ielts.org/take-a-test/test-types/ielts-academic-test',
  'resource_category': 'exam_guide',
  'exam_slug': 'ielts-academic',
  'exam_codes': <String>['ielts-academic'],
  'subject_codes': <String>[],
  'language': 'en',
  'publication_date': null,
  'retrieval_date': '2026-12-10',
  'license_status': 'verified',
  'commercial_use_status': 'unknown',
  'redistribution_status': 'not_allowed',
  'ai_training_status': 'unknown',
  'verification_status': 'approved',
  'acquisition_status': 'not_acquired',
  'record_origin': 'discovery',
};
