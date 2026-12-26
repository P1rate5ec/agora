/// Shared by the clients of the social modules.
library;

export '../../api/json_http.dart';

/// One path segment, safe in a URL.
String seg(String id) => Uri.encodeComponent(id);
