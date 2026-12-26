import '../api/json_http.dart' show AgoraApiException;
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

/// No answer, or a broken one: what was sent may have been done all the same. A refusal (4xx) says that it was not.
bool outcomeUnknown(Object e) => e is! VaultProblem && (e is! AgoraApiException || e.statusCode >= 500);
