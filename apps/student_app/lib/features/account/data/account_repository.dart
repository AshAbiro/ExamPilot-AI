import '../../../core/errors/failures.dart';
import '../../../core/network/api_client.dart';
import '../domain/auth_session.dart';

/// Talks to `/api/v1/auth/*`.
class AccountRepository {
  AccountRepository(this._api);

  final ApiClient _api;

  Future<Result<AuthSession>> register({
    required String email,
    required String password,
    required String displayName,
  }) async {
    final raw = await _api.postJson(
      '/api/v1/auth/register',
      body: <String, Object?>{'email': email, 'password': password, 'display_name': displayName},
      acceptStatus: const <int>{201},
    );
    return parseResult(raw, AuthSession.fromJson);
  }

  Future<Result<AuthSession>> login({required String email, required String password}) async {
    final raw = await _api.postJson(
      '/api/v1/auth/login',
      body: <String, Object?>{'email': email, 'password': password},
      acceptStatus: const <int>{200},
    );
    return parseResult(raw, AuthSession.fromJson);
  }

  Future<Result<AuthSession>> refresh(String refreshToken) async {
    final raw = await _api.postJson(
      '/api/v1/auth/refresh',
      body: <String, Object?>{'refresh_token': refreshToken},
      acceptStatus: const <int>{200},
    );
    return parseResult(raw, AuthSession.fromJson);
  }

  Future<Result<Object?>> logout(String accessToken) {
    return _api.postJson(
      '/api/v1/auth/logout',
      bearer: accessToken,
      acceptStatus: const <int>{204},
    );
  }
}
