/// Career stages: the API's one list (services/agora/modules/profile/stages.py; a test keeps them the same).
library;

const careerStages = {'undergrad': 'Undergraduate', 'masters': "Master's", 'phd': 'PhD', 'student': 'Student',
  'postdoc': 'Postdoc', 'faculty': 'Faculty', 'industry': 'Industry', 'independent': 'Independent',
  'retired': 'Retired', 'other': 'Other'};

const _aliases = {'phd_student': 'phd', 'phd student': 'phd', 'doctoral': 'phd', 'masters_student': 'masters',
  'master': 'masters', "master's": 'masters', 'undergraduate': 'undergrad', 'professor': 'faculty'};

/// The stage id for [value]; a value nobody knows is kept as written.
String canonicalStage(String value) {
  final key = value.trim().toLowerCase();
  final id = _aliases[key] ?? key;
  return careerStages.containsKey(id) ? id : value;
}

/// What to show a member for a stored stage.
String careerStageLabel(String value) {
  final id = canonicalStage(value);
  final text = careerStages[id] ?? id.replaceAll('_', ' ');
  return text.isEmpty ? text : text[0].toUpperCase() + text.substring(1);
}
