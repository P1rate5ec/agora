// The plain sentences the screen says about listings and loops.
import { formatDay } from "@/lib/format";
import type { Item, Leg, Loop } from "./api";

export const errorText = (e: unknown) => (e instanceof Error && e.message ? e.message : "That did not work. Try again.");

const REASONS: Record<string, string> = {
  human_samples: "it mentions human samples", controlled_substances: "it mentions controlled substances",
  select_agents: "it mentions dangerous pathogens or toxins", radioactive: "it mentions radioactive material",
  export_controlled: "it mentions export-controlled or weapons-related items", money: "it mentions money or payment",
  animal_or_endangered: "it mentions live or protected animals", unknown_category: "its kind of help is not recognised",
};
export const reasonText = (codes: string[]) => codes.map((c) => REASONS[c] ?? "it needs a second look").join(", ");

export function itemState(i: Item): { label: string; hint: string } {
  if (i.lapsed) return { label: "Lapsed", hint: "It is no longer matched. List it again if it still holds." };
  switch (i.status) {
    case "open": return { label: "Looking for a loop", hint: i.expires_at ? `Listed until ${formatDay(i.expires_at)}.` : "" };
    case "paused": return { label: "Paused", hint: "Not matched until you resume it." };
    case "draft": return { label: "Waiting for you", hint: "Your agent wrote this. It is not used until you approve it." };
    case "review": return { label: "Being checked by staff", hint: i.review_reasons.length ? `Stopped because ${reasonText(i.review_reasons)}.` : "" };
    case "reserved": return { label: "In a loop", hint: "You can change it once the loop is over." };
    case "used": return { label: "Done", hint: "" };
    case "rejected": return { label: "Not accepted", hint: "Staff did not allow this listing." };
    default: return { label: "Removed", hint: "" };
  }
}

export const hoursText = (h: number) => `${h} ${h === 1 ? "hour" : "hours"}`;

export function loopState(l: Loop): { label: string; next: string } {
  const people = `${l.accepted_count} of ${l.size}`;
  switch (l.status) {
    case "proposed":
      return l.my_answer
        ? { label: "Waiting for the others", next: `You accepted. ${people} people have said yes so far.` }
        : { label: "Your answer is needed", next: `Accept or decline. ${people} people have said yes so far.` };
    case "active": {
      if (l.legs.some((x) => x.can_confirm)) return { label: "On", next: "Arrange the details below. Confirm your part once you have received the help." };
      if (l.legs.some((x) => x.can_fail)) return { label: "On", next: "Do your favour. The person you help confirms it." };
      return { label: "On", next: "Your part is closed. Others are still finishing theirs." };
    }
    case "completed": return { label: "Finished", next: "Nothing more to do." };
    case "declined": return { label: "Not taken up", next: "Someone did not take part. Your offer and need are free again." };
    case "expired": return { label: "Ran out of time", next: "The date passed before this was settled." };
    default: return { label: "Cancelled", next: "This loop cannot go ahead. Your offer and need are free again." };
  }
}

/** One favour as a sentence, readable on its own (also by screen readers). */
export function legSentence(leg: Leg): string {
  const what = leg.you_get ? leg.gives || leg.gets_for_receiver : leg.you_give ? leg.gets_for_receiver || leg.gives : leg.gives;
  const detail = what ? `: ${what}` : "";
  if (leg.you_give) return `You help ${leg.receiver_name}${detail}`;
  if (leg.you_get) return `${leg.giver_name} helps you${detail}`;
  return `${leg.giver_name} helps ${leg.receiver_name}${detail}`;
}

export function circleSentence(l: Loop): string {
  const names = l.legs.map((x) => (x.giver_name === "You" ? "you" : x.giver_name));
  return `Help goes round in a circle of ${l.size}: ${names.join(", then ")}, then back to ${names[0]}.`;
}
