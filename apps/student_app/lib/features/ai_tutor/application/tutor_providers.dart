import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failures.dart';
import '../../../core/network/network_providers.dart';
import '../../account/application/auth_controller.dart';
import '../data/tutor_repository.dart';
import '../domain/tutor.dart';

final tutorRepositoryProvider = Provider<TutorRepository>(
  (ref) => TutorRepository(ref.watch(apiClientProvider)),
);

/// Whether the tutor can be used. Explain buttons are shown only when the
/// server says it is available: never a control that cannot work.
final tutorStatusProvider = FutureProvider.autoDispose<TutorStatus>((ref) async {
  ref.watch(authControllerProvider.select((session) => session?.email));
  final repository = ref.watch(tutorRepositoryProvider);
  final result = await ref
      .read(authControllerProvider.notifier)
      .authorized((token) => repository.status(token));
  return result.unwrap();
});
