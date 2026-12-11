import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../../core/errors/failures.dart';
import '../../../core/localization/l10n.dart';
import '../../../core/routing/routes.dart';
import '../../../core/theme/tokens.dart';
import '../../../shared/widgets/page_body.dart';
import '../../../shared/widgets/state_views.dart';
import '../application/auth_controller.dart';

/// Sign in, or create an account. Tokens stay in memory only.
class SignInScreen extends ConsumerStatefulWidget {
  const SignInScreen({super.key});

  @override
  ConsumerState<SignInScreen> createState() => _SignInScreenState();
}

class _SignInScreenState extends ConsumerState<SignInScreen> {
  final _formKey = GlobalKey<FormState>();
  final _email = TextEditingController();
  final _password = TextEditingController();
  final _name = TextEditingController();
  bool _register = false;
  bool _busy = false;
  AppFailure? _failure;

  @override
  void dispose() {
    _email.dispose();
    _password.dispose();
    _name.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!(_formKey.currentState?.validate() ?? false)) {
      return;
    }
    setState(() {
      _busy = true;
      _failure = null;
    });
    final auth = ref.read(authControllerProvider.notifier);
    final failure = _register
        ? await auth.register(email: _email.text, password: _password.text, displayName: _name.text)
        : await auth.signIn(email: _email.text, password: _password.text);
    if (!mounted) {
      return;
    }
    setState(() {
      _busy = false;
      _failure = failure;
    });
    if (failure == null) {
      // Back to the screen that asked for sign-in; Practice if opened directly.
      if (context.canPop()) {
        context.pop();
      } else {
        context.go(AppRoutes.practice);
      }
    }
  }

  String? _required(String? value) =>
      (value == null || value.trim().isEmpty) ? context.l10n.authFieldRequired : null;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final failure = _failure;
    return Scaffold(
      appBar: AppBar(title: Text(_register ? l10n.authTitleRegister : l10n.authTitleSignIn)),
      body: PageBody(
        children: <Widget>[
          Form(
            key: _formKey,
            child: AutofillGroup(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: <Widget>[
                  if (_register) ...<Widget>[
                    TextFormField(
                      controller: _name,
                      decoration: InputDecoration(labelText: l10n.authDisplayNameLabel),
                      autofillHints: const <String>[AutofillHints.name],
                      textInputAction: TextInputAction.next,
                      validator: _required,
                    ),
                    const SizedBox(height: AppSpacing.md),
                  ],
                  TextFormField(
                    controller: _email,
                    decoration: InputDecoration(labelText: l10n.authEmailLabel),
                    keyboardType: TextInputType.emailAddress,
                    autofillHints: const <String>[AutofillHints.email],
                    textInputAction: TextInputAction.next,
                    validator: _required,
                  ),
                  const SizedBox(height: AppSpacing.md),
                  TextFormField(
                    controller: _password,
                    decoration: InputDecoration(
                      labelText: l10n.authPasswordLabel,
                      helperText: _register ? l10n.authPasswordHint : null,
                    ),
                    obscureText: true,
                    autofillHints: <String>[
                      _register ? AutofillHints.newPassword : AutofillHints.password,
                    ],
                    validator: _required,
                    onFieldSubmitted: (_) => _submit(),
                  ),
                ],
              ),
            ),
          ),
          if (failure != null) ...<Widget>[
            const SizedBox(height: AppSpacing.md),
            Text(
              describeFailure(context, failure).body ?? describeFailure(context, failure).title,
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          ],
          const SizedBox(height: AppSpacing.lg),
          FilledButton(
            onPressed: _busy ? null : _submit,
            child: Text(_register ? l10n.authTitleRegister : l10n.signInAction),
          ),
          TextButton(
            onPressed: _busy
                ? null
                : () => setState(() {
                    _register = !_register;
                    _failure = null;
                  }),
            child: Text(_register ? l10n.authSwitchToSignIn : l10n.authSwitchToRegister),
          ),
          const SizedBox(height: AppSpacing.sm),
          Text(l10n.authSessionNote, style: Theme.of(context).textTheme.bodySmall),
        ],
      ),
    );
  }
}
