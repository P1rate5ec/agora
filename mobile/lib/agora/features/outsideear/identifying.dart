/// Finds details in a text that could show who wrote it or who it is about: names, places of work, contact details,
/// exact dates, references. The same rules as web/src/lib/outsideear/identifying.ts: change them together. It runs on
/// the phone only, sends and stores nothing, and is a helper, not a guarantee.
library;

enum FlagKind {
  name('looks like a name', 'someone'),
  institution('looks like a place of work', 'my institution'),
  contact('contact detail or link', '(removed)'),
  date('exact date', 'recently'),
  reference('paper, grant or title that can be looked up', 'a paper'),
  place('looks like a place', 'another place');

  const FlagKind(this.label, this.neutral);

  final String label;

  /// What a flagged detail is replaced with.
  final String neutral;
}

class Flag {
  const Flag(this.kind, this.text, this.start);

  final FlagKind kind;
  final String text;
  final int start;

  int get end => start + text.length;
}

const _w = r"[\p{Lu}][\p{L}'’\-]+";
const _org = r'(?:University|Universit[éàyä]t?|Universidad|Université|Institute|Institut|College|School|Hospital|Academy|Laborator(?:y|ies)|Laboratoire|Department|Centre|Center|Faculty|Foundation|Clinic)';
const _month = r'(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)';

RegExp _re(String source, {bool anyCase = false}) => RegExp(source, unicode: true, caseSensitive: !anyCase);

// Most telling first: a stretch of text is reported once, by the first rule that covers it.
final List<(FlagKind, RegExp)> _rules = [
  (FlagKind.contact, _re(r'[\p{L}\d._%+\-]+@[\p{L}\d.\-]+\.\p{L}{2,}')),
  (FlagKind.reference, _re(r'\b(?:https?:\/\/)?(?:doi\.org\/)?10\.\d{4,9}\/\S+', anyCase: true)),
  (FlagKind.contact, _re(r'\b\d{4}-\d{4}-\d{4}-\d{3}[\dXx]\b')),
  (FlagKind.contact, _re(r'\bhttps?:\/\/\S+|\bwww\.\S+|\b[a-z\d\-]+(?:\.[a-z\d\-]+)*\.(?:edu|org|com|net|ac\.[a-z]{2}|gov|ca|de|fr|uk|io)\b\S*', anyCase: true)),
  (FlagKind.contact, _re(r'(?<![\p{L}\d])@[\p{L}\d_.]{3,}')),
  (FlagKind.date, _re(r'\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}[\/.]\d{1,2}[\/.]\d{2,4}\b')),
  (FlagKind.contact, _re(r'(?<!\d)\+?\d[\d\s().\-]{7,}\d(?!\d)')),
  (FlagKind.reference, _re(r'\barXiv:?\s?\d{4}\.\d{4,5}\b|\b(?:grant|award|project|patent|thesis)\s+(?:no\.?|number|#)?\s*[A-Z\d][A-Z\d\/\-]*\d[A-Z\d\/\-]*', anyCase: true)),
  (FlagKind.reference, _re(r'[“"][^”"\n]{12,}[”"]')),
  (FlagKind.institution, _re('(?:$_w\\s+){0,3}$_org(?:\\s+(?:of|for|de|der|für)(?:\\s+(?:the|la))?(?:\\s+$_w){1,3})?')),
  (FlagKind.institution, _re('$_w(?:\\s+$_w)?\\s+[Ll]ab\\b')),
  (FlagKind.institution, _re(r'(?<![\p{L}\d])[A-Z]{3,6}(?![\p{L}\d])')),
  (FlagKind.name, _re('\\b(?:Dr|Prof|Professor|Doctor|Mr|Mrs|Ms|Mx|Sir)\\.?\\s+$_w(?:\\s+$_w){0,2}')),
  (FlagKind.date, _re('\\b\\d{1,2}(?:st|nd|rd|th)?\\s+(?:of\\s+)?$_month(?:,?\\s+\\d{4})?\\b|\\b$_month\\s+\\d{1,2}(?:st|nd|rd|th)?(?:,?\\s+\\d{4})?\\b')),
  (FlagKind.name, _re('(?<![\\p{L}])$_w(?:\\s+$_w){1,2}')),
  (FlagKind.place, _re('(?<=\\b(?:in|at|from|near|to)\\s)$_w')),
  (FlagKind.name, _re('(?<=\\b(?:supervisor|adviser|advisor|boss|professor|postdoc|colleague|student|mentor|collaborator|called|named|with|by),?\\s)$_w', anyCase: true)),
];

const _notNames = {'I', 'The', 'My', 'He', 'She', 'They', 'We', 'It', 'This', 'That', 'When', 'After', 'Before', 'But',
  'And', 'If', 'In', 'On', 'At', 'For', 'January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
  'September', 'October', 'November', 'December', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday',
  'Sunday', 'English', 'French', 'German', 'Chinese', 'Agora', 'Outside', 'Ear', 'PhD', 'Phd', 'Then', 'Now', 'Since',
  'Because', 'Our', 'His', 'Her', 'Their', 'What', 'How', 'Should', 'Can', 'Is', 'Do', 'Last', 'Also', 'However',
  'Yesterday', 'Today', 'Christmas', 'Python', 'Zoom'};

/// Capital letters that name nobody.
final Set<String> _common =
  'PI PIS MSC BSC HR AI DNA RNA PCR US USA UK EU OK CV IRB FAQ PDF MRI TA RA ECR ORCID'.split(' ').toSet();

/// [known]: names the phone already has (the writer's own, the people they want kept out). Each word of two or more
/// letters counts, in any case.
List<Flag> findIdentifying(String text, [List<String> known = const []]) {
  final out = <Flag>[];
  bool free(int start, int end) => out.every((f) => end <= f.start || start >= f.end);
  void add(FlagKind kind, int start, String raw) {
    final t = raw.replaceFirst(_re(r'[\s.,;:!?)\]]+$'), '');
    if (t.isNotEmpty && free(start, start + t.length)) out.add(Flag(kind, t, start));
  }
  final words = {
    for (final k in known)
      for (final x in k.split(_re(r'[\s,@]+')))
        x.trim().replaceAll(_re(r'^[.]+|[.]+$'), ''),
  }.where((x) => x.length > 1 && !_re(r'^(dr|prof|professor|mr|mrs|ms|the|of|and|university)$', anyCase: true).hasMatch(x))
    .toList();
  void run(FlagKind kind, RegExp re, {bool asIs = false}) {
    for (final m in re.allMatches(text)) {
      var start = m.start;
      var raw = m[0]!;
      if (!asIs && (kind == FlagKind.name || kind == FlagKind.place || kind == FlagKind.institution)) {
        // Drop an ordinary word that only starts a sentence ("The Lab", "My Postdoc").
        while (true) {
          final first = _re(r'^(\S+)\s*').firstMatch(raw);
          if (first == null || !_notNames.contains(first[1])) break;
          start += first[0]!.length;
          raw = raw.substring(first[0]!.length);
        }
        if (raw.isEmpty || !_re(r'^\p{Lu}').hasMatch(raw) || _common.contains(raw.toUpperCase())) continue;
        if (raw != m[0] && !_re(r'\s').hasMatch(raw) && kind == FlagKind.name
            && !_re(r'^\p{Lu}\p{L}+$').hasMatch(raw)) {
          continue;
        }
      }
      add(kind, start, raw);
    }
  }
  for (final (kind, re) in _rules.take(2)) {
    run(kind, re);
  }
  if (words.isNotEmpty) {
    run(FlagKind.name,
      _re('(?<![\\p{L}\\d])(?:${words.map(RegExp.escape).join('|')})(?![\\p{L}\\d])', anyCase: true), asIs: true);
  }
  for (final (kind, re) in _rules.skip(2)) {
    run(kind, re);
  }
  return out..sort((a, b) => a.start - b.start);
}

/// The text with one flagged stretch replaced by a neutral word.
String neutralise(String text, Flag f) =>
  f.end <= text.length && text.substring(f.start, f.end) == f.text
    ? text.replaceRange(f.start, f.end, f.kind.neutral) : text;
