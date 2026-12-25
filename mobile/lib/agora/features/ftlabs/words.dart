/// The words of web/src/components/ftlabs/labels.ts. No code or id reaches a member.
library;

import 'client.dart';

String statusWords(String s) => switch (s) {
  'requested' => 'Asked', 'scoped' => 'Plan to agree', 'agreed' => 'Agreed', 'training' => 'Training',
  'trained' => 'Ready to check', 'accepted' => 'Accepted', 'handed_over' => 'Handed over', 'declined' => 'Declined',
  _ => 'Ended' };

String runWords(String s) => switch (s) {
  'queued' => 'Waiting', 'running' => 'Training', 'succeeded' => 'Finished', 'failed' => 'Did not finish',
  'cancelled' => 'Stopped', _ => 'Removed' };

String placeWords(String p) => p == 'group_workspace' ? 'On our group’s own workspace' : 'On Agora’s training computer';

String sourceWords(String s) => switch (s) {
  'active' => 'Permission given', 'needs_confirm' => 'Needs a new confirmation', _ => 'Withdrawn' };

const _history = {
  'requested': 'Asked the lab', 'plan_proposed': 'Proposed a plan', 'plan_changed': 'Proposed a new plan',
  'agreed': 'Agreed to the plan', 'source_added': 'Registered data',
  'source_confirmed': 'Confirmed the permission for data', 'source_withdrawn': 'Withdrew the permission for data',
  'source_unconfirmed': 'Data needs a new confirmation', 'file_stored': 'Sent a data file',
  'training_queued': 'Started training', 'training_started': 'Training began',
  'training_stopped': 'Training was stopped', 'training_done': 'Training finished',
  'training_failed': 'Training did not finish', 'exam_passed': 'The model passed the exam',
  'exam_failed': 'The model did not pass the exam', 'accepted': 'Accepted the model',
  'accepted_manually': 'Accepted the model after the group’s own check',
  'payment_not_told': 'The payment deal could not be updated', 'changes_requested': 'Asked the lab for changes',
  'handed_over': 'Recorded the hand-over', 'ownership_registered': 'Ownership was recorded',
  'files_removed': 'Removed the files', 'downloaded': 'Downloaded a model file',
  'dataset_card': 'Updated the notes on the data', 'model_card': 'Updated the notes on the model',
  'declined': 'Declined the request', 'cancelled': 'Ended the project', 'failed': 'Ended the project',
};

String historyWords(String kind) => _history[kind] ?? 'Updated the project';

String percent(double share) => '${(share * 100).round()}%';

const _ended = {'declined', 'cancelled', 'failed'};

const steps = ['Ask', 'Plan', 'Data', 'Train', 'Check', 'Hand over'];

/// "Step 3 of 6: Data", or null once it has ended or is done.
String? stepWords(Engagement e) {
  final i = switch (e.status) {
    'requested' || 'scoped' => 1,
    'agreed' => e.hasData ? 3 : 2,
    'training' => 3,
    'trained' => 4,
    'accepted' => 5,
    _ => -1,
  };
  return i < 0 || _ended.contains(e.status) ? null : 'Step ${i + 1} of ${steps.length}: ${steps[i]}';
}

/// What happens next, for the person reading.
String nextStep(Engagement e) {
  final c = e.can;
  return switch (e.status) {
    'requested' => c.isStaff ? 'Read the goal. Propose a plan on the website.' : '${e.labName} reads your goal and proposes a plan.',
    'scoped' => c.agree ? 'Read the plan below. If it is right, agree to it.'
      : c.isStaff ? 'Waiting for ${e.groupName} to agree to the plan.' : 'A group admin reads the plan and agrees to it.',
    'agreed' => !e.hasData ? (c.isMember ? 'Register the data the model should learn from, on the website.'
        : 'Waiting for ${e.groupName} to register its data.')
      : '${e.labName} starts the training.',
    'training' => 'Training is under way. We will notify you when it ends.',
    'trained' => !e.examMode ? (c.decide ? 'Try the model, then accept it or ask for changes.' : 'The group checks the model.')
      : e.readyToAccept.isNotEmpty ? (c.decide ? 'The model passed the exam. Accept it or ask for changes.'
          : 'A group admin accepts the model or asks for changes.')
      : 'Run the agreed exam on the model and add the result, on the website.',
    'accepted' => 'Download the model and record that you received it, on the website.',
    'handed_over' => 'All done. The model is yours.',
    'declined' => '${e.labName} cannot take this on. You can ask another lab.',
    _ => 'This project has ended. Its files were removed.',
  };
}

/// What a run did to the error on examples kept aside, in one sentence.
String resultLine(TrainingRun r) {
  final before = r.metrics['eval_loss_before'], after = r.metrics['eval_loss_after'];
  if (before is! num || after is! num || before <= 0) return '';
  final change = ((1 - after / before) * 100).round();
  final tail = ' (${before.toStringAsFixed(2)} before, ${after.toStringAsFixed(2)} after)';
  return change > 0 ? 'Its error on examples kept aside fell by $change%$tail.'
    : 'Its error on examples kept aside did not get lower$tail.';
}
