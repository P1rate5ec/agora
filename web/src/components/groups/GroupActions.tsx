"use client";
// Group page actions: copy the group's link (public groups) and leave the group behind a confirmation sheet.
import { useState } from "react";
import { useRouter } from "next/navigation";
import { groups, type Group } from "@/lib/api/groups";
import { groupJoinLink } from "@/lib/groupLink";
import { forget, invalidate } from "@/lib/queryCache";
import { BottomSheet, toast } from "@/components/kit";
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

/** Copy a public group's directory link (people still ask to join). Private groups are shared by admins only, with
 * signed invite links (Manage group), never a raw id. */
export function copyGroupLink(group: Pick<Group, "id">): Promise<boolean> {
  return copyText(groupJoinLink(group.id), "Group link");
}

/** Leave the group, behind a confirmation sheet (2-step). */
export function LeaveGroupSheet({ group, open, onClose }: { group: Group; open: boolean; onClose: () => void }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function leave() {
    setBusy(true);
    setErr(null);
    try {
      await groups.leave(group.id);
      forget(["groups", group.id]);  // its page is on its way out: asking for it again would only answer "no access"
      invalidate(["groups", "mine"]);
      onClose();
      toast({ message: `You left ${group.name}`, tone: "success" });
      router.push("/chats");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not leave the group");
    } finally {
      setBusy(false);
    }
  }
  return (
    <BottomSheet open={open} onClose={() => !busy && onClose()} title={`Leave ${group.name}?`}
      description="You stop getting its messages. To come back, you need a new invite or an admin's approval."
      footer={<div className="sheet-foot">
        <button type="button" className="btn" onClick={onClose} disabled={busy}>Stay</button>
        <button type="button" className="btn btn-danger" onClick={() => void leave()} disabled={busy}>{busy ? "Leaving…" : "Leave group"}</button>
      </div>}>
      {group.my_role === "admin" && <p className="small">You are an admin. Make sure another member can run the group before you go.</p>}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
    </BottomSheet>
  );
}

/** Archive the group for good, behind a confirmation sheet. Admins only (the API checks). */
export function ArchiveGroupSheet({ group, open, onClose }: { group: Group; open: boolean; onClose: () => void }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function archive() {
    setBusy(true);
    setErr(null);
    try {
      await groups.archive(group.id);
      forget(["groups", group.id]);  // its page is on its way out: asking for it again would only answer "no access"
      invalidate(["groups", "mine"]);
      onClose();
      toast({ message: `${group.name} is archived`, tone: "success" });
      router.push("/chats");
    } catch (e) {
      setErr(e instanceof Error && e.message ? e.message : "Could not archive the group. Try again.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <BottomSheet open={open} onClose={() => !busy && onClose()} title={`Archive ${group.name}?`}
      description="The group closes for everyone: it leaves your lists, nobody can join and invite links stop working. This cannot be undone here."
      footer={<div className="sheet-foot">
        <button type="button" className="btn" onClick={onClose} disabled={busy}>Keep group</button>
        <button type="button" className="btn btn-danger" onClick={() => void archive()} disabled={busy}>{busy ? "Archiving…" : "Archive group"}</button>
      </div>}>
      {err && <p role="alert" className="alert alert-error">{err}</p>}
    </BottomSheet>
  );
}
