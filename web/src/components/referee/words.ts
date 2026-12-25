import type { RefereeAnswer, RefereeSession } from "@/lib/api/referee";

const mine = (s: RefereeSession) => (s.your_side === "b" ? s.party_b : s.party_a);
const theirs = (s: RefereeSession) => (s.your_side === "b" ? s.party_a : s.party_b);

export const otherName = (s: RefereeSession) => theirs(s).name ?? "a private group";
/** "you" or the name of the group you act for. */
export const myName = (s: RefereeSession) => (mine(s).kind === "user" ? "You" : mine(s).name ?? "Your group");

export const STATUS: Record<RefereeSession["status"], string> = {
  proposed: "Agreeing the questions", approved: "Collecting both texts", done: "Answered", cancelled: "Cancelled", expired: "Ran out of time",
};
export const ANSWERS: Record<RefereeAnswer, string> = { yes: "Yes", no: "No", cannot_say: "Cannot say" };
export const HISTORY: Record<string, string> = {
  proposed: "proposed this check", edited: "changed the questions", approved: "agreed to the questions", agreed: "noted that both sides agreed",
  secret_submitted: "gave a text", ran: "answered the questions", cancelled: "cancelled", expired: "closed it: time ran out", erased: "erased both texts",
  key_destroyed: "destroyed the last key", check_requested: "asked for this check",
};
