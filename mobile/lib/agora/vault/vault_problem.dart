import '../widgets/errors.dart' show friendlyError;

/// Something went wrong in the vault that the member can understand: [message] is shown as it is.
class VaultProblem implements Exception {
  const VaultProblem(this.message);

  final String message;

  @override
  String toString() => message;
}

/// The words for [e]: a [VaultProblem]'s own message, or the app's plain-language line.
String vaultProblemText(Object e) => e is VaultProblem ? e.message : friendlyError(e);
