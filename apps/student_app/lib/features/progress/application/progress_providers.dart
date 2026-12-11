import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failures.dart';
import '../../../core/network/network_providers.dart';
import '../../account/application/auth_controller.dart';
import '../domain/progress.dart';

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
