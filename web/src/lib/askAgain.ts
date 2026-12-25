import { ApiError } from "@/lib/api/http";

/** The server's waiting-period refusal ("You can ask again on <date>.") in friendlier words, else null. */
export function askAgainMessage(e: unknown, name: string): string | null {
  if (!(e instanceof ApiError) || e.status !== 429) return null;
  const day = /^You can ask again on (.+)\.$/.exec(e.message)?.[1];
  return day ? `You asked ${name} not long ago. You can ask again on ${day}.` : null;
}
