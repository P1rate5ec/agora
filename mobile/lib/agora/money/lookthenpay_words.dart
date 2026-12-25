/// What a purchase means for the person looking at it: one status, one next step, and the story so far. The same as the
/// web's (web/src/components/lookthenpay/words.ts), except that handing over and paying are done on the website.
library;

import 'kit.dart' show PathState;
import 'lookthenpay_api.dart';
import 'money_text.dart';

const kindWords = {'dataset': 'Dataset', 'model': 'Model', 'code': 'Code', 'document': 'Document', 'other': 'Other'};
const formatWords = {'csv': 'CSV table', 'tsv': 'TSV table', 'json': 'JSON', 'jsonl': 'JSON Lines',
  'parquet': 'Parquet', 'zip': 'ZIP archive', 'gzip': 'GZIP file', 'pdf': 'PDF', 'png': 'PNG picture',
  'jpeg': 'JPEG picture', 'hdf5': 'HDF5 file', 'sqlite': 'SQLite database'};

String purchaseStatus(Purchase p) => switch (p.state) {
  'awaiting_deposit' => 'Waiting for the file',
  'deposited' => switch (p.money) {
    'held' => 'Paid, ready to check', 'disputed' => 'In dispute', _ => 'Waiting for payment' },
  'exchanged' => 'Completed', 'exchange_failed' => 'Payment not released yet', 'refunded' => 'Refunded',
  'cancelled' => 'Cancelled', 'expired' => 'Ran out of time', _ => p.state.replaceAll('_', ' '),
};

/// Whether this side has something to do.
bool purchaseYourTurn(Purchase p) => const ['hand_over', 'pay', 'check', 'retry'].contains(p.next)
  || (p.next == 'download' && !p.downloaded);

/// The next step in one title and a sentence or two. [other]: the other person's name.
({String title, String text}) purchaseNext(Purchase p, String other) {
  final price = moneyText(p.price, p.currency);
  final until = dateWords(p.expiresAt);
  final by = until.isEmpty ? '' : ' until $until';
  final youHave = until.isEmpty ? '' : ' You have until $until.';
  final (title, text) = switch (p.next) {
    'hand_over' => ('Hand over the file', '$other wants to buy this for $price. $other cannot open the file before the '
      'payment is released.$youHave'),
    'wait_for_file' => ('Waiting for $other', '$other has$by to hand over the file. You are asked to pay only once the '
      'file is here and matches the listing.'),
    'pay' => ('The file is here', 'The next step is the payment of $price. The money goes to $other only if every claim '
      'passes. If a claim fails, you get all of it back.$youHave'),
    'wait_for_payment' => ('Waiting for $other to pay', 'Your file is encrypted and ready. $other has$by to pay $price.'),
    'check' => ('Ready to check', 'The payment is confirmed. If every claim passes, ${p.buying
      ? 'the file is yours and the payment is released' : 'the payment is released to you and the file goes to the buyer'}'
      ' in the same step. If one fails, the buyer gets the money back and the file is erased.'),
    'wait_for_decision' => ('A dispute is open', 'Nothing moves until it is decided. The deal shows the details.'),
    'retry' => ('The claims passed, but the payment could not be released', 'Nobody has lost anything: the file is still '
      'locked and the money has not moved. Try again, or stop and have the money returned.'),
    'download' => ('Every claim passed. The file is yours', 'Save it to this phone. It is decrypted here and compared '
      'with the file that was checked.${until.isEmpty ? '' : ' You can download it until $until.'}'),
    _ => _over(p, other, price),
  };
  return (title: capital(title), text: capital(text));
}

(String, String) _over(Purchase p, String other, String price) {
  final failed = p.results.values.where((v) => !v).length;
  return switch (p.state) {
    'exchanged' when !p.buying => ('Sold', p.money == 'sending'
      ? 'Every claim passed. Your payment of $price is on its way.'
      : 'Every claim passed and the payment of $price was released.'),
    'exchanged' => ('Completed', 'The time to download this file is over, and Agora has erased its copy.'),
    'refunded' => ('Refunded', '${failed == 0 ? '' : failed == 1 ? 'One claim did not pass. '
      : '$failed claims did not pass. '}${p.buying
        ? 'Your payment of $price goes back to your card. The bank can take some days to show it.'
        : 'The payment went back to $other.'} The file was erased.'),
    'cancelled' => ('Cancelled', 'Nothing was paid, and any file that was handed over was erased.'),
    'expired' => ('This ran out of time', 'Nothing was paid, and any file that was handed over was erased.'),
    _ => (purchaseStatus(p), ''),
  };
}

const _steps = {'requested': 'Purchase started', 'deposited': 'File handed over and matched to the listing',
  'funded': 'Payment confirmed', 'check_passed': 'Every claim passed', 'check_failed': 'A claim did not pass',
  'exchanged': 'File and payment released', 'exchange_failed': 'The payment could not be released',
  'refunded': 'Payment returned to the buyer, file erased', 'stopped': 'Stopped', 'expired': 'Ran out of time',
  'cancelled': 'Cancelled', 'late_payment_refunded': 'A late payment was returned',
  'downloaded': 'File downloaded and matched'};
const _stops = {'check_failed', 'exchange_failed', 'refunded', 'stopped', 'expired', 'cancelled'};

/// The story so far, then the steps still to come.
List<(String, String, PathState)> purchasePath(Purchase p) {
  final ahead = switch (p.state) {
    'awaiting_deposit' => ['Seller hands over the file', 'Buyer pays', 'Claims are checked', 'File and payment released'],
    'deposited' => [if (p.money != 'held') 'Buyer pays', 'Claims are checked', 'File and payment released'],
    'exchange_failed' => ['File and payment released'],
    _ => [if (p.next == 'download' && !p.downloaded) 'Buyer downloads the file'],
  };
  return [
    for (final (step, at) in p.history) if (step != 'reminded')
      (_steps[step] ?? 'Updated', timeWords(at), _stops.contains(step) ? PathState.stopped : PathState.done),
    for (final (i, label) in ahead.indexed) (label, '', i == 0 ? PathState.now : PathState.ahead),
  ];
}
