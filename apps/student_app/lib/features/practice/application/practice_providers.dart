import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failures.dart';
import '../../../core/network/network_providers.dart';
import '../../account/application/auth_controller.dart';
import '../../exams/domain/exam.dart';
import '../data/attempt_repository.dart';
import '../domain/attempt.dart';

final attemptRepositoryProvider = Provider<AttemptRepository>(
  (ref) => AttemptRepository(ref.watch(apiClientProvider)),
);

/// The signed-in learner's most recent attempts (first page).
final attemptListProvider = FutureProvider.autoDispose<PageResult<AttemptSummary>>((ref) async {
  ref.watch(authControllerProvider.select((session) => session?.email));
  final repository = ref.watch(attemptRepositoryProvider);
  final result = await ref
      .read(authControllerProvider.notifier)
      .authorized((token) => repository.list(token));
  return result.unwrap();
});

/// One attempt, kept up to date as answers are saved and the attempt is submitted.
class AttemptController extends AsyncNotifier<AttemptDetail> {
  AttemptController(this.attemptId);

  final String attemptId;

  AttemptRepository get _repository => ref.read(attemptRepositoryProvider);
  AuthController get _auth => ref.read(authControllerProvider.notifier);

  @override
  Future<AttemptDetail> build() async {
    final repository = ref.watch(attemptRepositoryProvider);
    final result = await _auth.authorized((token) => repository.get(token, attemptId));
    return result.unwrap();
  }

  /// Saves one answer. Returns the failure, if any, for the screen to show.
  Future<AppFailure?> answer(int position, Object? response) async {
    final result = await _auth.authorized(
      (token) => _repository.answer(token, attemptId, position, response),
    );
    if (!ref.mounted) {
      return null;
    }
    switch (result) {
      case Success<AttemptItem>(:final value):
        final current = state.value;
        if (current != null) {
          state = AsyncData<AttemptDetail>(current.withItem(value));
        }
        return null;
      case Failure<AttemptItem>(:final failure):
        if (failure is ServerFailure && failure.code == 'attempt_expired') {
          ref.invalidateSelf(); // the server submitted it; reload the results
        }
        return failure;
    }
  }

  Future<AppFailure?> submit() async {
    final result = await _auth.authorized((token) => _repository.submit(token, attemptId));
    if (!ref.mounted) {
      return null;
    }
    switch (result) {
      case Success<AttemptDetail>(:final value):
        state = AsyncData<AttemptDetail>(value);
        ref.invalidate(attemptListProvider);
        return null;
      case Failure<AttemptDetail>(:final failure):
        return failure;
    }
  }
}

final attemptControllerProvider = AsyncNotifierProvider.autoDispose
    .family<AttemptController, AttemptDetail, String>(AttemptController.new);
