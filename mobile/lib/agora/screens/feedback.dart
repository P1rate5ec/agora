import 'package:material_ui/material_ui.dart';

import '../features/feature_forms.dart';
import '../services.dart';

/// "How is Agora for you?": one rating and a few words, to the support team (`POST /v1/support/feedback`).
class FeedbackScreen extends StatefulWidget {
  const FeedbackScreen({super.key});

  @override
  State<FeedbackScreen> createState() => _FeedbackScreenState();
}

class _FeedbackScreenState extends State<FeedbackScreen> {
  static const _words = {5: 'Very good', 4: 'Good', 3: 'All right', 2: 'Poor', 1: 'Very poor'};

  final _text = TextEditingController();
  int? _rating;

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormPage(title: 'Feedback', action: 'Send',
    dirty: () => _text.text.trim().isNotEmpty,
    check: () => _rating == null ? 'Choose one of the five first.' : null,
    run: () async {
      await AgoraScope.of(context).agora.care.sendFeedback(_rating!, _text.text.trim());
      return true;
    },
    children: [
      Text('How is Agora working for you?', style: Theme.of(context).textTheme.titleMedium),
      RadioGroup<int>(groupValue: _rating, onChanged: (v) => setState(() => _rating = v), child: Column(children: [
        for (final e in _words.entries) RadioListTile<int>(contentPadding: EdgeInsets.zero, value: e.key, title: Text(e.value)),
      ])),
      Field(label: 'What should we change? (optional)', helper: 'Do not include passwords or codes.', controller: _text,
        maxLength: 5000, lines: 4),
    ]);
}
