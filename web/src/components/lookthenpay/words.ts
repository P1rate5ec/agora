/** What a purchase means for the person looking at it: one status, one next step, and the story so far. */
import { formatDay } from "@/lib/format";
import { money } from "@/components/deals/parts";
import type { Purchase } from "@/lib/api/lookthenpay";
import type { StepState } from "@/components/deals/parts";

export const KIND_WORDS: Record<string, string> = { dataset: "Dataset", model: "Model", code: "Code", document: "Document", other: "Other" };

export function statusOf(p: Purchase): string {
  switch (p.state) {
    case "awaiting_deposit": return "Waiting for the file";
    case "deposited": return p.money === "held" ? "Paid, ready to check" : p.money === "disputed" ? "In dispute" : "Waiting for payment";
    case "exchanged": return "Completed";
    case "exchange_failed": return "Payment not released yet";
    case "refunded": return "Refunded";
    case "cancelled": return "Cancelled";
    case "expired": return "Ran out of time";
  }
}
/** Whether this side has something to do. */
export function yourTurn(p: Purchase): boolean {
  return ["hand_over", "pay", "check", "retry", "download"].includes(p.next) && !(p.next === "download" && p.history.some((h) => h.step === "downloaded"));
}

/** The next step in one title and one or two sentences. `other` is the other person's name. */
export function nextWords(p: Purchase, other: string): { title: string; text: string } {
  const price = money(p.price_minor, p.currency);
  const until = p.expires_at ? formatDay(p.expires_at) : "";
  const by = until ? ` until ${until}` : "";
  switch (p.next) {
    case "hand_over": return { title: "Hand over the file", text: `${other} wants to buy this for ${price}. Choose the file you listed. It is encrypted on this device before it is sent, and ${other} cannot open it before the payment is released.${until ? ` You have until ${until}.` : ""}` };
    case "wait_for_file": return { title: `Waiting for ${other}`, text: `${other} has${by} to hand over the file. You are asked to pay only once the file is here and matches the listing.` };
    case "pay": return { title: "The file is here. Pay to have it checked", text: `You pay ${price} by card. The money goes to ${other} only if every claim passes. If a claim fails, you get all of it back.${until ? ` You have until ${until}.` : ""}` };
    case "wait_for_payment": return { title: `Waiting for ${other} to pay`, text: `Your file is encrypted and ready. ${other} has${by} to pay ${price}.` };
    case "check": return { title: "Ready to check", text: `The payment is confirmed. If every claim passes, ${p.role === "buyer" ? "the file is yours and the payment is released" : "the payment is released to you and the file goes to the buyer"} in the same step. If one fails, the buyer gets the money back and the file is erased.` };
    case "wait_for_decision": return { title: "A dispute is open", text: "Nothing moves until the arbiter has decided. The Deal Card shows the details." };
    case "retry": return { title: "The claims passed, but the payment could not be released", text: "Nobody has lost anything: the file is still locked and the money has not moved. Try again, or stop and have the money returned." };
    case "download": return { title: "Every claim passed. The file is yours", text: `Download it to this device. It is decrypted here and compared with the file that was checked.${until ? ` You can download it until ${until}.` : ""}` };
    case "done": return doneWords(p, other, price);
  }
}

function doneWords(p: Purchase, other: string, price: string): { title: string; text: string } {
  const failed = Object.values(p.results).filter((v) => v === false).length;
  switch (p.state) {
    case "exchanged": return p.role === "seller"
      ? { title: "Sold", text: p.money === "sending" ? `Every claim passed. Your payment of ${price} is on its way.` : `Every claim passed and the payment of ${price} was released.` }
      : { title: "Completed", text: "The time to download this file is over, and Agora has erased its copy." };
    case "refunded": return { title: "Refunded", text: `${failed ? `${failed === 1 ? "One claim" : `${failed} claims`} did not pass. ` : ""}${p.role === "buyer" ? `Your payment of ${price} goes back to your card. The bank can take some days to show it.` : `The payment went back to ${other}.`} The file was erased.` };
    case "cancelled": return { title: "Cancelled", text: "Nothing was paid, and any file that was handed over was erased." };
    case "expired": return { title: "This ran out of time", text: "Nothing was paid, and any file that was handed over was erased. The purchase can be started again from the listing." };
    default: return { title: statusOf(p), text: "" };
  }
}

const STEP_WORDS: Record<string, string> = {
  requested: "Purchase started", deposited: "File handed over and matched to the listing", funded: "Payment confirmed",
  check_passed: "Every claim passed", check_failed: "A claim did not pass", exchanged: "File and payment released", exchange_failed: "The payment could not be released",
  refunded: "Payment returned to the buyer, file erased", stopped: "Stopped", expired: "Ran out of time", cancelled: "Cancelled",
  late_payment_refunded: "A late payment was returned", reminded: "Reminder sent", downloaded: "File downloaded and matched",
};
/** The story so far, then the steps still to come. */
export function timeline(p: Purchase): { label: string; at?: string; state: StepState }[] {
  const past = p.history.filter((h) => h.step !== "reminded").map((h) => ({ label: STEP_WORDS[h.step] ?? "Updated", at: h.at,
    state: (["check_failed", "exchange_failed", "refunded", "stopped", "expired", "cancelled"].includes(h.step) ? "stopped" : "done") as StepState }));
  const ahead: string[] = p.state === "awaiting_deposit" ? ["Seller hands over the file", "Buyer pays", "Claims are checked", "File and payment released"]
    : p.state === "deposited" ? (p.money === "held" ? ["Claims are checked", "File and payment released"] : ["Buyer pays", "Claims are checked", "File and payment released"])
      : p.state === "exchange_failed" ? ["File and payment released"] : p.next === "download" && !p.history.some((h) => h.step === "downloaded") ? ["Buyer downloads the file"] : [];
  return [...past, ...ahead.map((label, i) => ({ label, state: (i === 0 ? "now" : "ahead") as StepState }))];
}
