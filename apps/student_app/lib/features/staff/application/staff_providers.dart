import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failures.dart';
import '../../../core/network/network_providers.dart';
import '../../exams/domain/exam.dart';
import '../data/staff_repository.dart';
import '../domain/staff_models.dart';

final staffRepositoryProvider = Provider<StaffRepository>(
  (ref) => StaffRepository(ref.watch(apiClientProvider)),
);

/// A verified staff token and who it belongs to. Kept in memory only: it is
/// gone when the app closes, and nothing is written to disk.
class StaffSession {
  const StaffSession({required this.token, required this.identity});

  final String token;
  final StaffIdentity identity;
}

class StaffController extends Notifier<StaffSession?> {
  @override
  StaffSession? build() => null;

  /// Checks the token with the server. Returns the failure, if any.
  Future<AppFailure?> signIn(String token) async {
    final trimmed = token.trim();
    final result = await ref.read(staffRepositoryProvider).me(trimmed);
    switch (result) {
      case Success<StaffIdentity>(:final value):
        state = StaffSession(token: trimmed, identity: value);
        return null;
      case Failure<StaffIdentity>(:final failure):
        return failure;
    }
  }

  void signOut() => state = null;
}

final staffControllerProvider = NotifierProvider<StaffController, StaffSession?>(
  StaffController.new,
);

String _token(Ref ref) {
  final session = ref.watch(staffControllerProvider);
  if (session == null) {
    throw const ServerFailure(statusCode: 401, code: 'unauthorized', message: 'Sign in as staff.');
  }
  return session.token;
}

final pendingQuestionsProvider = FutureProvider.autoDispose<PageResult<StaffQuestion>>(
  (ref) async => (await ref.watch(staffRepositoryProvider).pendingQuestions(_token(ref))).unwrap(),
);

final staffOverviewProvider = FutureProvider.autoDispose<StaffOverview>(
  (ref) async => (await ref.watch(staffRepositoryProvider).overview(_token(ref))).unwrap(),
);

/// Learners matching a search ('' for all).
final staffLearnersProvider = FutureProvider.autoDispose.family<PageResult<StaffLearner>, String>(
  (ref, search) async =>
      (await ref
              .watch(staffRepositoryProvider)
              .learners(_token(ref), search: search.isEmpty ? null : search))
          .unwrap(),
);

final staffWritingQueueProvider = FutureProvider.autoDispose<PageResult<StaffWritingItem>>(
  (ref) async => (await ref.watch(staffRepositoryProvider).writingQueue(_token(ref))).unwrap(),
);

final pendingContentProvider = FutureProvider.autoDispose
    .family<PageResult<StaffContentItem>, StaffContentKind>(
      (ref, kind) async =>
          (await ref.watch(staffRepositoryProvider).pendingContent(_token(ref), kind)).unwrap(),
    );
