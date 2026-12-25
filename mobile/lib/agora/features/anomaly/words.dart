/// The words of web/src/components/anomaly/words.ts. No API code is ever shown to a member.
library;

import 'client.dart';

const directionWords = {
  'up': 'Higher, or more than expected',
  'down': 'Lower, or less than expected',
  'appeared': 'Something showed up that should not be there',
  'missing': 'Something expected did not show up',
  'flat': 'Nothing changed, but it should have',
  'shifted': 'It moved: another place, time or color',
  'unstable': 'It kept changing for no reason',
  'other': 'Something else',
};

String directionText(String d) => directionWords[d] ?? directionWords['other']!;

const factLabels = {
  'system': 'What you studied',
  'method': 'How you measured it',
  'quantity': 'What you measured',
  'direction': 'Which way it went',
  'expected': 'What you expected',
  'observed': 'What you saw',
  'magnitude': 'How big the surprise was',
  'conditions': 'The conditions',
  'other_names': 'Other names for it',
};

const sameLabels = {
  'system': 'What was studied',
  'quantity': 'What was measured',
  'direction': 'Which way the result went',
  'method': 'How it was measured',
  'conditions': 'The conditions',
  'size': 'How big the surprise was',
};

String comparingWords(String? c) => switch (c) {
  'outdated' => 'Needs saving again',
  'waiting' => 'Comparing starts soon',
  'on' => 'Being compared',
  _ => 'Not compared',
};

String comparingText(String? c) => switch (c) {
  'outdated' => 'The way we compare results has improved. Change this entry and save it again to have it compared.',
  'waiting' => 'Comparing starts a few days after an entry is written or rewritten.',
  'on' => 'Compared with other people’s results once a day. You will get a notification if someone fits.',
  _ => 'This entry is only kept, not compared with other people’s.',
};

String matchStatus(AnomalyMatch m) => m.needsMe ? 'Needs your answer' : switch (m.status) {
  'pending' => 'Waiting',
  'declined' => 'You said no',
  'introduced' => 'Introduced',
  'connected' => 'Names shared',
  _ => 'Ended',
};
