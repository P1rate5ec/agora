"use client";
// Group page actions: copy the group's link (public groups) or jump to invite links (admins), and leave the group
// behind a confirmation sheet.
import { useState } from "react";
import { useRouter } from "next/navigation";
import { groups, type Group } from "@/lib/api/groups";
import { groupJoinLink } from "@/lib/groupLink";
import { invalidate } from "@/lib/queryCache";
import { BottomSheet, toast } from "@/components/kit";
import { Glyph } from "@/components/Glyph";
import "@/styles/chats.css";

export async function copyText(text: string, what: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    toast({ message: `${what} copied`, tone: "success" });
    return true;
  } catch {
    toast({ message: "Could not copy. Select the link and copy it.", tone: "error" });
    return false;
  }
}

/** Public group: anyone may share its directory link (people still ask to join). Private group: only admins invite,
 * with signed invite links (no raw id is shown). Members of a private group see no share button. */
export function ShareGroupButton({ group }: { group: Group }) {
  if (group.visibility === "public") {
    return (
      <button type="button" className="btn" onClick={() => void copyText(groupJoinLink(group.id), "Group link")}>
        <Glyph k="send" size="sm" /> Copy group link
      </button>
    );
  }
  if (group.my_role === "admin") {
    return (
      <a className="btn" href="#links-h" onClick={(e) => {
        const el = document.getElementById("links-h");
        if (!el) return;
        e.preventDefault();
        el.scrollIntoView?.({ behavior: "smooth", block: "start" });
      }}><Glyph k="send" size="sm" /> Invite people</a>
    );
  }
  return null;
}

export function LeaveGroup({ group }: { group: Group }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function leave() {
    setBusy(true);
    setErr(null);
    try {
      await groups.leave(group.id);
      invalidate(["groups"]);
      setOpen(false);
      toast({ message: `You left ${group.name}`, tone: "success" });
      router.push("/chats");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not leave the group");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="leave-zone">
      <button type="button" className="btn btn-sm btn-danger" onClick={() => setOpen(true)} aria-haspopup="dialog">Leave group</button>
      <BottomSheet open={open} onClose={() => !busy && setOpen(false)} title={`Leave ${group.name}?`}
        description="You stop getting its messages. To come back, you need a new invite or an admin's approval."
        footer={<div className="sheet-foot">
          <button type="button" className="btn" onClick={() => setOpen(false)} disabled={busy}>Stay</button>
          <button type="button" className="btn btn-danger" onClick={() => void leave()} disabled={busy}>{busy ? "Leaving…" : "Leave group"}</button>
        </div>}>
        {group.my_role === "admin" && <p className="small">You are an admin. Make sure another member can run the group before you go.</p>}
        {err && <p role="alert" className="alert alert-error">{err}</p>}
      </BottomSheet>
    </div>
  );
}
