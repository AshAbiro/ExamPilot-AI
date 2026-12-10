import 'package:material_ui/material_ui.dart';

import '../../../core/localization/l10n.dart';
import '../../../shared/widgets/status_labels.dart';

/// Resource types offered as filters (the most common kinds for students).
const List<String> resourceTypeFilters = <String>[
  'exam_guide',
  'syllabus',
  'sample_questions',
  'admission_circular',
  'prospectus',
  'exam_notice',
  'study_guide',
  'dataset',
];

/// Source categories offered as filters. Commercial platforms are never listed
/// publicly, so they are not offered.
const List<String> sourceCategoryFilters = <String>[
  'english_proficiency',
  'university_admission',
  'national_academic',
  'government_employment',
  'international_exam',
  'professional_exam',
  'open_educational_resource',
  'research_dataset',
  'current_affairs',
];

String resourceTypeLabel(AppLocalizations l10n, String value) => switch (value) {
  'sample_questions' => l10n.resourceTypeSampleQuestions,
  'past_paper' => l10n.resourceTypePastPaper,
  'syllabus' => l10n.resourceTypeSyllabus,
  'exam_guide' => l10n.resourceTypeExamGuide,
  'textbook' => l10n.resourceTypeTextbook,
  'dataset' => l10n.resourceTypeDataset,
  'audio' => l10n.resourceTypeAudio,
  'article' => l10n.resourceTypeArticle,
  'reference' => l10n.resourceTypeReference,
  'prospectus' => l10n.resourceTypeProspectus,
  'admission_circular' => l10n.resourceTypeAdmissionCircular,
  'exam_notice' => l10n.resourceTypeExamNotice,
  'marking_scheme' => l10n.resourceTypeMarkingScheme,
  'assessment_rubric' => l10n.resourceTypeAssessmentRubric,
  'study_guide' => l10n.resourceTypeStudyGuide,
  'research_paper' => l10n.resourceTypeResearchPaper,
  'transcript' => l10n.resourceTypeTranscript,
  'video' => l10n.resourceTypeVideo,
  'image' => l10n.resourceTypeImage,
  'statistical_dataset' => l10n.resourceTypeStatisticalDataset,
  'vocabulary_resource' => l10n.resourceTypeVocabulary,
  _ => l10n.resourceTypeOther,
};

String sourceCategoryLabel(AppLocalizations l10n, String value) => switch (value) {
  'english_proficiency' => l10n.sourceCategoryEnglishProficiency,
  'university_admission' => l10n.sourceCategoryUniversityAdmission,
  'national_academic' => l10n.sourceCategoryNationalAcademic,
  'government_employment' => l10n.sourceCategoryGovernmentEmployment,
  'international_exam' => l10n.sourceCategoryInternationalExam,
  'professional_exam' => l10n.sourceCategoryProfessionalExam,
  'open_educational_resource' => l10n.sourceCategoryOpenEducation,
  'research_dataset' => l10n.sourceCategoryResearchDataset,
  'current_affairs' => l10n.sourceCategoryCurrentAffairs,
  _ => l10n.sourceCategoryOther,
};

String authorityLabel(AppLocalizations l10n, String value) => switch (value) {
  'official_exam_body' => l10n.authorityOfficialExamBody,
  'government' => l10n.authorityGovernment,
  'academic_institution' => l10n.authorityAcademic,
  'international_organization' => l10n.authorityInternational,
  'research_publisher' => l10n.authorityResearch,
  'open_community' => l10n.authorityOpenCommunity,
  'news_agency' => l10n.authorityNews,
  'commercial' => l10n.authorityCommercial,
  _ => l10n.authorityUnknown,
};

String linkStatusLabel(AppLocalizations l10n, String value) => switch (value) {
  'reachable' => l10n.linkReachable,
  'redirected' => l10n.linkRedirected,
  'unreachable' => l10n.linkUnreachable,
  'blocked_by_policy' => l10n.linkBlocked,
  _ => l10n.linkUnchecked,
};

String permissionLabel(AppLocalizations l10n, String value) => switch (value) {
  'allowed' => l10n.permissionAllowed,
  'conditional' => l10n.permissionConditional,
  'not_allowed' => l10n.permissionNotAllowed,
  _ => l10n.permissionUnknown,
};

String contentLanguageLabel(AppLocalizations l10n, String value) => switch (value) {
  'en' => l10n.contentLanguageEnglish,
  'bn' => l10n.contentLanguageBangla,
  'mixed' => l10n.contentLanguageMixed,
  'other' => l10n.contentLanguageOther,
  _ => l10n.contentLanguageUnknown,
};

/// Review state of a source-directory entry, with an icon (not colour alone).
StatusTag sourceReviewTag(BuildContext context, String value) {
  final l10n = context.l10n;
  return switch (value) {
    'approved' => StatusTag(
      label: l10n.reviewApproved,
      icon: Icons.verified_outlined,
      emphasis: true,
    ),
    'pending_review' => StatusTag(label: l10n.reviewPending, icon: Icons.hourglass_empty),
    'discovered' => StatusTag(label: l10n.reviewNotReviewed, icon: Icons.help_outline),
    _ => StatusTag(label: l10n.reviewOther, icon: Icons.block),
  };
}
