import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failures.dart';
import '../domain/learner_profile.dart';
import 'auth_controller.dart';

/// The signed-in learner's account and profile.
final accountInfoProvider = FutureProvider.autoDispose<AccountInfo>((ref) async {
  ref.watch(authControllerProvider.select((session) => session?.email));
  final repository = ref.watch(accountRepositoryProvider);
  final result = await ref
      .read(authControllerProvider.notifier)
      .authorized((token) => repository.me(token));
  return result.unwrap();
});
