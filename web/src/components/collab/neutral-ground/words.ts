// Plain words for what the API sends: states, what happened in the log, and what comes next in a room.
import type { LogLine, ResultStatus, Room, RoomStatus, Run, RunStatus, Side } from "./client";

export const ROOM_WORD: Record<RoomStatus, string> = {
  proposed: "Waiting for an answer", open: "Open", wiping: "Being wiped", wiped: "Wiped", cancelled: "Cancelled", failed: "Could not be made",
};
export const RUN_WORD: Record<RunStatus, string> = {
  proposed: "Waiting for approval", queued: "Starting", running: "Running", succeeded: "Finished", failed: "Stopped with an error",
  timeout: "Stopped: time limit reached", oom: "Stopped: not enough memory", output_rejected: "Stopped: its result files were not accepted",
  error: "Could not run", declined: "Declined", withdrawn: "Withdrawn", outdated: "Out of date", voided: "Closed with the room",
};
export const RESULT_WORD: Record<ResultStatus, string> = {
  pending: "Needs signatures", released: "Signed by both groups", declined: "Declined", voided: "Closed with the room",
};
export const RUN_HELP: Partial<Record<RunStatus, string>> = {
  failed: "The program ended with an error. What it printed is not kept, because it could show the other group’s data. Test the program on made-up files first.",
  timeout: "Propose it again with a longer time limit, or make the program faster.",
  oom: "Propose a version that reads the files piece by piece.",
  output_rejected: "A program may write only the result files named in the proposal, and only ordinary files of a limited size. Nothing was kept.",
  outdated: "The files in the room changed after this was proposed, so the approvals no longer count. Propose it again.",
};
const NOTE: Record<string, string> = {
  room_closed: "The room was closed while the program ran.", paused: "Agora has paused programs for safety. Try again later.",
  interrupted: "The program was interrupted on the server. Nothing was kept. Propose it again.",
};
export const runHelp = (r: Run) => (r.info?.note && NOTE[r.info.note]) || RUN_HELP[r.status] || null;

export const isPast = (r: Room) => r.status === "wiped" || r.status === "cancelled";
export const isLive = (r: Run) => r.status === "queued" || r.status === "running";
export const my = (r: Room): Side | undefined => r.groups.find((g) => g.mine);
export const other = (r: Room): Side | undefined => r.groups.find((g) => !g.mine);
/** How a group is called on screen. A private group is not named to the other side until it accepts. */
export function sideName(r: Room, groupId: string | null | undefined): string {
  const g = r.groups.find((x) => x.group_id === groupId);
  return g?.name ?? "the other group";
}
/** The two groups as a title. */
export function between(r: Room): string {
  const names = r.groups.map((g) => g.name ?? "a private group");
  return names.length > 1 ? names.join(" and ") : `${names[0] ?? "A group"} and an invited group`;
}

export function fileSize(n: number | null | undefined): string {
  if (n === null || n === undefined) return "";
  if (n < 1000) return `${n} bytes`;
  if (n < 1_000_000) return `${Math.round(n / 100) / 10} KB`;
  return `${Math.round(n / 100_000) / 10} MB`;
}
export function seconds(ms: number): string {
  const s = Math.round(ms / 1000);
  return s < 120 ? `${s} seconds` : `${Math.round(s / 60)} minutes`;
}

/** File names the room accepts: letters, digits, dot, dash and underscore. */
export function roomName(name: string): string {
  const clean = name.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").replace(/[^A-Za-z0-9._-]+/g, "_").slice(-128);
  return /^\.*$/.test(clean) ? "file" : clean;
}

export interface Next { title: string; text: string; mine: boolean }
/** The one thing to do now, and who has to do it. */
export function nextStep(r: Room, runs: Run[]): Next {
  const them = other(r)?.name ?? "the other group";
  const say = (mine: boolean, title: string, text: string): Next => ({ mine, title, text });
  if (r.managed && (r.status === "proposed" || r.status === "failed")) return say(false, "Continue where you agreed on this room", "Your groups set it up from another part of Agora.");
  if (r.status === "proposed") {
    if (r.waiting_for_me.includes("accept")) return say(true, "Your answer is needed", "Read what the room is for, then accept or decline.");
    return r.my_group_ids.includes(r.group_a_id)
      ? say(false, `Waiting for ${r.group_b_id ? them : "the person you invited"}`, "An admin there has to accept. A proposal without an answer closes after 14 days.")
      : say(false, "Waiting for an admin of your group", "Only an admin of your group can accept or decline.");
  }
  if (r.status === "failed") {
    return r.my_group_ids.includes(r.group_a_id) ? say(false, "The room could not be made", `An admin of ${them} can try again, or you can cancel.`)
      : say(r.i_am_admin, "The room could not be made", r.i_am_admin ? "Nothing was stored. You can try again." : "An admin of your group can try again.");
  }
  if (r.status === "wiping") return say(false, "The room is closed and is being wiped", "Nothing can be added or taken out any more.");
  if (r.status === "wiped") return say(false, "This room is gone", "Its files and results were deleted. The log below stays.");
  if (r.status === "cancelled") return say(false, "This proposal was cancelled", "No room was made and no file was stored.");
  if (r.managed) return say(false, "Continue where you agreed on this room", "Your groups opened it from another part of Agora. Files, programs and signatures are handled there.");
  if (r.waiting_for_me.includes("approve")) return say(true, "A program needs your approval", "Read it under Programs before you decide.");
  if (r.waiting_for_me.includes("sign")) return say(true, "A result needs your signature", "It can leave the room only when both groups sign.");
  if (runs.some(isLive)) return say(false, "A program is running", "This page updates by itself.");
  const count = (g: Side | undefined) => (g ? r.staged_counts[g.group_id] ?? 0 : 0);
  if (count(my(r)) === 0) return say(true, "Add your group’s files", `${them[0]!.toUpperCase()}${them.slice(1)} sees how many files you added, never what is in them.`);
  if (count(other(r)) === 0) return say(false, `Waiting for files from ${them}`, "You can already write the program meanwhile.");
  if (runs.some((x) => x.status === "proposed")) return say(false, `Waiting for ${them} to approve a program`, "It runs as soon as an admin of each group has approved it.");
  if (r.exports.some((e) => e.status === "pending")) return say(false, "A result waits for signatures", "An admin of each group has to sign before it can leave.");
  if (runs.length === 0) return say(r.i_am_admin, "Propose a program", "It reads both groups’ files inside the room and writes only the result files you name.");
  return say(false, "Nothing is waiting", "Propose another program, download signed results, or wipe the room when you are done.");
}

const LOG_WORD: Record<string, string> = {
  proposed: "proposed the room", accepted: "accepted the room", provisioned: "The room was made", provision_failed: "The room could not be made",
  cancelled: "cancelled or declined the proposal", manifest: "listed files", input_staged: "put a file into the room", file_removed: "took a file out of the list and the room",
  run_proposed: "proposed a program", run_approved: "approved a program", run_declined: "declined a program", run_withdrawn: "withdrew a program",
  run_outdated: "changed the files, so a proposed program is out of date", run: "A program ran", export_requested: "asked for signatures on a result",
  export_signed: "signed a result", export_declined: "declined a result", export_released: "Both groups signed: a result may leave",
  output_read: "downloaded a result", signature_lapsed: "A decision no longer counts: that person is no longer an admin",
  wiped: "wiped the room", wipe_failed: "The wipe did not finish; Agora keeps trying",
};
const ALONE = new Set(["provisioned", "provision_failed", "run", "export_released", "signature_lapsed", "wipe_failed"]);

/** One line of the log. The other group's people are shown as their group. */
export function logText(r: Room, l: LogLine): string {
  const word = LOG_WORD[l.action] ?? l.action.replace(/_/g, " ");
  if (ALONE.has(l.action)) return word;
  if (l.actor_id === "system") {
    if (l.action === "wiped") return l.data?.reason === "expired" ? "The room reached its end date and was wiped"
      : l.data?.reason === "group_closed" ? "One of the groups closed, so the room was wiped" : "The room was wiped";
    if (l.action === "cancelled") return "The proposal closed without an answer";
    return word[0]!.toUpperCase() + word.slice(1);
  }
  const mine = l.group_id ? r.my_group_ids.includes(l.group_id) : false;
  const who = l.group_id ? (mine ? "Your group" : sideName(r, l.group_id)) : "Someone";
  return `${who[0]!.toUpperCase()}${who.slice(1)} ${word}`;
}
