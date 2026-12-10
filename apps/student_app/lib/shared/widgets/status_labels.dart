import 'package:material_ui/material_ui.dart';

import '../../core/localization/l10n.dart';
import '../../core/theme/tokens.dart';

String categoryLabel(AppLocalizations l10n, String value) => switch (value) {
  'language_proficiency' => l10n.categoryLanguageProficiency,
  'university_admission' => l10n.categoryUniversityAdmission,
  'school_board' => l10n.categorySchoolBoard,
  'civil_service' => l10n.categoryCivilService,
  'recruitment' => l10n.categoryRecruitment,
  'standardized_test' => l10n.categoryStandardizedTest,
  'professional_certification' => l10n.categoryProfessionalCertification,
  _ => l10n.categoryOther,
};

String verificationLabel(AppLocalizations l10n, String value) => switch (value) {
  'verified' => l10n.verificationVerified,
  'partially_verified' => l10n.verificationPartiallyVerified,
  'outdated' => l10n.verificationOutdated,
  _ => l10n.verificationUnverified,
};

String availabilityLabel(AppLocalizations l10n, String value) => switch (value) {
  'available' => l10n.availabilityAvailable,
  'in_development' => l10n.availabilityInDevelopment,
  'retired' => l10n.availabilityRetired,
  _ => l10n.availabilityPlanned,
};

/// Small non-interactive label. Uses an icon as well as colour so the status
/// is not conveyed by colour alone.
class StatusTag extends StatelessWidget {
  const StatusTag({required this.label, required this.icon, this.emphasis = false, super.key});

  factory StatusTag.verification(BuildContext context, String value) {
    final icon = switch (value) {
      'verified' => Icons.verified_outlined,
      'partially_verified' => Icons.rule,
      'outdated' => Icons.history,
      _ => Icons.help_outline,
    };
    return StatusTag(
      label: verificationLabel(context.l10n, value),
      icon: icon,
      emphasis: value == 'verified',
    );
  }

  final String label;
  final IconData icon;
  final bool emphasis;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final background = emphasis ? scheme.primaryContainer : scheme.surfaceContainerHighest;
    final foreground = emphasis ? scheme.onPrimaryContainer : scheme.onSurfaceVariant;
    return DecoratedBox(
      decoration: BoxDecoration(color: background, borderRadius: AppRadius.chip),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: AppSpacing.sm, vertical: AppSpacing.xs),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            Icon(icon, size: AppSizes.iconSm, color: foreground),
            const SizedBox(width: AppSpacing.xs),
            Text(
              label,
              style: Theme.of(context).textTheme.labelMedium?.copyWith(color: foreground),
            ),
          ],
        ),
      ),
    );
  }
}
