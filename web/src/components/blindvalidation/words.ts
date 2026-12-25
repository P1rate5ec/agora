// Plain words for a study: whose turn it is, what happens now, and the steps from sealing to publishing.
import type { ReadingValue, Study } from "@/lib/api/blindvalidation";
import { day, timeLeft, type Step } from "@/components/trust/parts";
import { money } from "@/components/escrow/DealCard";

export const READING: Record<ReadingValue, string> = { held: "The prediction held", did_not_hold: "The prediction did not hold", unclear: "Unclear" };
export const isEnded = (s: Study) => ["cancelled", "withdrawn", "expired"].includes(s.state);
export const isOver = (s: Study) => isEnded(s) || s.published;
export const myTurn = (s: Study) => !isOver(s) && (s.waiting_on === s.your_role || (s.state === "opened" && s.actions.includes("publish")));
export const otherName = (s: Study) => (s.your_role === "team" ? s.lab_name ?? "the lab" : s.team_name ?? "the team");
export const priceText = (s: { price_minor: number; currency: string }) => (s.price_minor ? money(s.price_minor, s.currency) : "Unpaid");

/** One sentence: what the study waits for, from the reader's side. */
export function nowTitle(s: Study): string {
  const team = s.your_role === "team";
  const other = otherName(s);
  const funded = !s.price_minor || !!s.funded_at;
  switch (s.state) {
    case "draft": return "Seal your prediction";
    case "prediction_sealed": return "Choose a lab";
    case "lab_invited": return team ? `Waiting for ${other} to answer your invitation` : `${other} invites you to run this study`;
    case "lab_accepted": return team ? (s.change_request ? `${cap(other)} asks for a change to the protocol` : "Write the protocol") : `Waiting for the protocol from ${other}`;
    case "protocol_sealed": return team ? `Waiting for ${other} to agree to the protocol` : "Read the protocol and answer";
    case "protocol_agreed": return team ? (funded ? `${cap(other)} is running the experiment` : "Pay into escrow so the lab can start")
      : funded ? "Run the experiment and send your result" : `Waiting for ${other} to pay into escrow`;
    case "result_in": return team ? "The result is in: open your prediction" : `Waiting for ${other} to open the prediction`;
    case "opened": return s.published ? "Published" : s.publish_at ? `Opened. It becomes public on ${day(s.publish_at)} at the latest` : "Opened";
    case "cancelled": return "This study was cancelled";
    case "withdrawn": return "The lab left this study";
    case "expired": return "This study ended without a result";
  }
}
const cap = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);

/** The date that matters now, for lists and the box at the top. */
export function deadlineLine(s: Study, now = Date.now()): string {
  if (isOver(s)) return "";
  const [at, what] = s.state === "lab_invited" ? [s.invite_expires_at, "to answer"] : s.state === "result_in" ? [s.open_by, "to open the prediction"]
    : s.state === "opened" ? [null, ""] : [s.result_deadline, "until the result is due"];
  if (!at) return "";
  const left = timeLeft(at, now);
  return left ? `${cap(left)} ${what} (${day(at)})` : `The date has passed (${day(at)})`;
}

const ORDER: Study["state"][] = ["draft", "prediction_sealed", "lab_invited", "lab_accepted", "protocol_sealed", "protocol_agreed", "result_in", "opened"];
export function studySteps(s: Study): Step[] {
  const team = s.team_name ?? "The team", lab = s.lab_name ?? "The lab";
  const at = ORDER.indexOf(s.state);
  const paid = s.price_minor > 0, funded = !paid || !!s.funded_at;
  const rows: { title: string; note?: string; done: boolean }[] = [
    { title: "The prediction is sealed", note: s.prediction_sealed_at ? `Sealed on ${day(s.prediction_sealed_at)}. The lab cannot see it.` : `${team} writes it down before anything is measured.`, done: at > 0 || !!s.prediction_sealed_at },
    { title: "A lab agrees to run the study", note: s.lab_name && at >= 3 ? `${lab} confirmed that they have no tie to ${team}.` : "It must have no tie to the team.", done: at >= 3 },
    { title: "Both agree on the protocol", note: "What is measured, how, and when a sample does not count.", done: at >= 5 },
    ...(paid ? [{ title: "The price goes into escrow", note: s.funded_at ? `${priceText(s)}, paid in on ${day(s.funded_at)}.` : `${priceText(s)}. It is held there until the result is in.`, done: at >= 5 && funded }] : []),
    { title: "The lab sends its result", note: s.result_at ? `Sent on ${day(s.result_at)}.` : "Still without knowing the prediction.", done: !!s.result_at },
    { title: "Prediction and result open together", note: s.opened_at ? `Opened on ${day(s.opened_at)}.` : undefined, done: at >= 7 },
    { title: "The outcome is published, whatever it is", note: s.published_at ? `Published on ${day(s.published_at)}.` : s.publish_at ? `On ${day(s.publish_at)}, or as soon as both agree.` : undefined, done: s.published },
  ];
  const current = isEnded(s) ? -1 : rows.findIndex((r) => !r.done);
  return rows.map((r, i) => ({ title: r.title, note: r.note, state: r.done ? "done" : i === current ? "current" : "todo" }));
}

/** The end of a day the member picked (a date input), as an instant. */
export const endOfDay = (date: string): string => new Date(`${date}T23:59:00`).toISOString();
export function paymentLine(s: Study): string {
  switch (s.payment_state) {
    case "released": return "The lab was paid.";
    case "pending": return "The payment to the lab is on its way.";
    case "refunded": return "The money went back to the team.";
    case "refund_pending": return "The money is on its way back to the team.";
    default: return s.funded_at ? "The money is held in escrow." : "Nothing was paid yet.";
  }
}
