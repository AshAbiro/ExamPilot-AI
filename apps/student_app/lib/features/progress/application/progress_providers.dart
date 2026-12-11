import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failures.dart';
import '../../../core/network/network_providers.dart';
import '../../account/application/auth_controller.dart';
import '../domain/progress.dart';
import '../domain/study_plan.dart';

/// The signed-in learner's progress from `/api/v1/me/progress`.
final progressProvider = FutureProvider.autoDispose<Progress>((ref) async {
  ref.watch(authControllerProvider.select((session) => session?.email));
  final api = ref.watch(apiClientProvider);
  final result = await ref
      .read(authControllerProvider.notifier)
      .authorized(
        (token) async =>
            parseResult(await api.getJson('/api/v1/me/progress', bearer: token), Progress.fromJson),
      );
  return result.unwrap();
});

/// The signed-in learner's study plan; days are counted in the device's time zone.
final studyPlanProvider = FutureProvider.autoDispose<StudyPlan>((ref) async {
  ref.watch(authControllerProvider.select((session) => session?.email));
  final api = ref.watch(apiClientProvider);
  final offset = DateTime.now().timeZoneOffset.inMinutes;
  final result = await ref
      .read(authControllerProvider.notifier)
      .authorized(
        (token) async => parseResult(
          await api.getJson(
            '/api/v1/me/study-plan',
            bearer: token,
            query: <String, Object?>{'utc_offset_minutes': offset},
          ),
          StudyPlan.fromJson,
        ),
      );
  return result.unwrap();
});
