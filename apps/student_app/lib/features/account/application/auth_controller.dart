import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/failures.dart';
import '../../../core/network/network_providers.dart';
import '../data/account_repository.dart';
import '../domain/auth_session.dart';

final accountRepositoryProvider = Provider<AccountRepository>(
  (ref) => AccountRepository(ref.watch(apiClientProvider)),
);

/// The signed-in learner, or `null`. Held in memory only.
class AuthController extends Notifier<AuthSession?> {
  @override
  AuthSession? build() => null;

  Future<AppFailure?> signIn({required String email, required String password}) async {
    final result = await ref
        .read(accountRepositoryProvider)
        .login(email: email.trim(), password: password);
    return _accept(result);
  }

  Future<AppFailure?> register({
    required String email,
    required String password,
    required String displayName,
  }) async {
    final result = await ref
        .read(accountRepositoryProvider)
        .register(email: email.trim(), password: password, displayName: displayName.trim());
    return _accept(result);
  }

  /// Forgets the session locally, after the server has already ended it
  /// (for example after signing out everywhere or deleting the account).
  void forget() => state = null;

  Future<void> signOut() async {
    final session = state;
    state = null;
    if (session != null) {
      // Best effort: the local session is gone either way.
      await ref.read(accountRepositoryProvider).logout(session.accessToken);
    }
  }

  Future<Result<AuthSession>>? _pendingRefresh;

  /// Runs [call] with the current access token. If the token has expired
  /// (401), refreshes it once and retries; if that fails, signs out.
  ///
  /// Concurrent callers share one refresh: presenting the same refresh token
  /// twice looks like token theft to the server, which then ends every session.
  Future<Result<T>> authorized<T>(Future<Result<T>> Function(String accessToken) call) async {
    final session = state;
    if (session == null) {
      return Failure<T>(
        const ServerFailure(statusCode: 401, code: 'unauthorized', message: 'Please sign in.'),
      );
    }
    final first = await call(session.accessToken);
    if (!_isUnauthorized(first)) {
      return first;
    }
    final current = state;
    if (current != null && !identical(current, session)) {
      return call(current.accessToken); // another request already refreshed
    }
    final pending = _pendingRefresh ??= ref
        .read(accountRepositoryProvider)
        .refresh(session.refreshToken);
    final refreshed = await pending;
    if (identical(_pendingRefresh, pending)) {
      _pendingRefresh = null;
    }
    switch (refreshed) {
      case Success<AuthSession>(:final value):
        if (identical(state, session)) {
          state = value;
        }
        return call(value.accessToken);
      case Failure<AuthSession>():
        if (identical(state, session)) {
          state = null;
        }
        return first;
    }
  }

  AppFailure? _accept(Result<AuthSession> result) {
    switch (result) {
      case Success<AuthSession>(:final value):
        state = value;
        return null;
      case Failure<AuthSession>(:final failure):
        return failure;
    }
  }

  static bool _isUnauthorized<T>(Result<T> result) => switch (result) {
    Failure<T>(failure: ServerFailure(statusCode: 401)) => true,
    _ => false,
  };
}

final authControllerProvider = NotifierProvider<AuthController, AuthSession?>(AuthController.new);
