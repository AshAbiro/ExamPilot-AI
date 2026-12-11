import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/localization/l10n.dart';
import '../../../core/routing/routes.dart';
import '../../../core/theme/tokens.dart';
import '../../../shared/widgets/page_body.dart';
import '../../../shared/widgets/state_views.dart';
import '../../account/application/auth_controller.dart';
import '../application/tutor_providers.dart';

/// The tutor explains answers the learner can already see. It is reached
/// from those answers; this tab says whether it is on and how to use it.
/// With no AI service on the server there is no input at all.
class TutorScreen extends ConsumerWidget {
  const TutorScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final signedIn = ref.watch(authControllerProvider) != null;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.tutorTitle), actions: const <Widget>[SettingsButton()]),
      body: !signedIn
          ? MessageView(
              icon: Icons.forum_outlined,
              title: l10n.tutorTitle,
              body: l10n.tutorSignInBody,
              action: FilledButton(
                onPressed: () => context.push(AppRoutes.signIn),
                child: Text(l10n.signInAction),
              ),
            )
          : ref
                .watch(tutorStatusProvider)
                .when(
                  loading: () => const LoadingView(),
                  error: (error, stackTrace) =>
                      FailureView(error: error, onRetry: () => ref.invalidate(tutorStatusProvider)),
                  data: (status) => !status.available
                      ? MessageView(
                          icon: Icons.forum_outlined,
                          title: l10n.tutorUnavailableTitle,
                          body: l10n.tutorUnavailableBody,
                        )
                      : PageBody(
                          children: <Widget>[
                            SectionHeader(l10n.tutorHowTitle),
                            Text(l10n.tutorHowBody),
                            const SizedBox(height: AppSpacing.md),
                            Text(l10n.tutorUsage(status.usedToday, status.dailyLimit)),
                            const SizedBox(height: AppSpacing.md),
                            Text(l10n.tutorNotice, style: Theme.of(context).textTheme.bodySmall),
                          ],
                        ),
                ),
    );
  }
}
