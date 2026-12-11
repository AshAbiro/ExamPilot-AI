import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failures.dart';
import '../../../core/network/network_providers.dart';
import '../../account/application/auth_controller.dart';
import '../../exams/domain/exam.dart';
import '../data/writing_repository.dart';
import '../domain/writing.dart';

final writingRepositoryProvider = Provider<WritingRepository>(
  (ref) => WritingRepository(ref.watch(apiClientProvider)),
);

/// Approved writing tasks.
final writingTasksProvider = FutureProvider.autoDispose<PageResult<WritingTask>>((ref) async {
  ref.watch(authControllerProvider.select((session) => session?.email));
  final repository = ref.watch(writingRepositoryProvider);
  final result = await ref
      .read(authControllerProvider.notifier)
      .authorized((token) => repository.tasks(token));
  return result.unwrap();
});

/// The learner's own writing responses, newest first.
final writingSubmissionsProvider = FutureProvider.autoDispose<PageResult<WritingSubmission>>((
  ref,
) async {
  ref.watch(authControllerProvider.select((session) => session?.email));
  final repository = ref.watch(writingRepositoryProvider);
  final result = await ref
      .read(authControllerProvider.notifier)
      .authorized((token) => repository.submissions(token));
  return result.unwrap();
});

/// One response: save the draft, submit it, or delete it.
class WritingController extends AsyncNotifier<WritingSubmission> {
  WritingController(this.submissionId);

  final String submissionId;

  WritingRepository get _repository => ref.read(writingRepositoryProvider);
  AuthController get _auth => ref.read(authControllerProvider.notifier);

  @override
  Future<WritingSubmission> build() async {
    final repository = ref.watch(writingRepositoryProvider);
    final result = await _auth.authorized((token) => repository.get(token, submissionId));
    return result.unwrap();
  }

  Future<AppFailure?> _apply(Future<Result<WritingSubmission>> Function(String token) call) async {
    final result = await _auth.authorized(call);
    if (!ref.mounted) {
      return null;
    }
    switch (result) {
      case Success<WritingSubmission>(:final value):
        state = AsyncData<WritingSubmission>(value);
        ref.invalidate(writingSubmissionsProvider);
        return null;
      case Failure<WritingSubmission>(:final failure):
        return failure;
    }
  }

  Future<AppFailure?> save(String body) =>
      _apply((token) => _repository.save(token, submissionId, body));

  Future<AppFailure?> submit() => _apply((token) => _repository.submit(token, submissionId));

  Future<AppFailure?> delete() async {
    final result = await _auth.authorized((token) => _repository.delete(token, submissionId));
    if (ref.mounted) {
      ref.invalidate(writingSubmissionsProvider);
    }
    return switch (result) {
      Success<void>() => null,
      Failure<void>(:final failure) => failure,
    };
  }
}

final writingControllerProvider = AsyncNotifierProvider.autoDispose
    .family<WritingController, WritingSubmission, String>(WritingController.new);
