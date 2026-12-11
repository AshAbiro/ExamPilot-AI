import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/errors/failures.dart';
import '../../../core/routing/routes.dart';
import '../../account/application/auth_controller.dart';
import '../application/practice_providers.dart';
import '../domain/attempt.dart';
import 'attempt_screen.dart';

/// Starts an attempt on the server and opens it, or explains why it could
/// not start (for example, no approved questions match yet). Completes when
/// the learner leaves the attempt screen.
Future<void> startAndOpenAttempt(
  BuildContext context,
  WidgetRef ref, {
  required String mode,
  required int questionCount,
  int? durationMinutes,
  String? questionType,
  String? subjectSlug,
  bool reviewOnly = false,
}) async {
  final repository = ref.read(attemptRepositoryProvider);
  final result = await ref
      .read(authControllerProvider.notifier)
      .authorized(
        (token) => repository.start(
          token,
          mode: mode,
          questionCount: questionCount,
          durationMinutes: durationMinutes,
          questionType: questionType,
          subjectSlug: subjectSlug,
          reviewOnly: reviewOnly,
        ),
      );
  if (!context.mounted) {
    return;
  }
  switch (result) {
    case Success<AttemptDetail>(:final value):
      ref.invalidate(attemptListProvider);
      await context.push(AppRoutes.attempt(value.summary.id));
    case Failure<AttemptDetail>(:final failure):
      showFailureSnackBar(context, failure);
  }
}
