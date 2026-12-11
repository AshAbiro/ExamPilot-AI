import '../../../core/errors/failures.dart';
import '../../../core/network/api_client.dart';
import '../domain/auth_session.dart';
import '../domain/learner_profile.dart';

/// Talks to `/api/v1/auth/*` and the signed-in learner's `/api/v1/me` routes.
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

  Future<Result<AccountInfo>> me(String token) async {
    return parseResult(await _api.getJson('/api/v1/me', bearer: token), AccountInfo.fromJson);
  }

  /// Partial update: only the keys in [changes] are changed; null clears a field.
  Future<Result<Object?>> updateProfile(String token, Map<String, Object?> changes) {
    return _api.send('PATCH', '/api/v1/me/profile', bearer: token, body: changes);
  }

  Future<Result<Object?>> changePassword(
    String token, {
    required String currentPassword,
    required String newPassword,
  }) {
    return _api.postJson(
      '/api/v1/me/password',
      bearer: token,
      body: <String, Object?>{'current_password': currentPassword, 'new_password': newPassword},
      acceptStatus: const <int>{204},
    );
  }

  Future<Result<Object?>> logoutAll(String token) {
    return _api.postJson('/api/v1/auth/logout-all', bearer: token, acceptStatus: const <int>{204});
  }

  /// Everything the server stores about the learner, as decoded JSON.
  Future<Result<Object?>> export(String token) => _api.getJson('/api/v1/me/export', bearer: token);

  Future<Result<Object?>> deleteAccount(String token, {required String password}) {
    return _api.send(
      'DELETE',
      '/api/v1/me',
      bearer: token,
      body: <String, Object?>{'password': password, 'confirm': true},
      acceptStatus: const <int>{204},
    );
  }
}
