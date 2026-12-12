"use client";
import { useState } from "react";
import { avatars } from "@/lib/api/avatars";
import type { Visibility } from "@/lib/api/types";
import { useApi } from "@/lib/useApi";
import { forgetMember } from "@/lib/members";
import { VisibilitySelect } from "../VisibilitySelect";
import { Skeleton, toast } from "../kit";

/** For a picture, "Followers" counts as connections only (never wider): the picture route does not look up follows. */
const PICTURE_LEVELS: Partial<Record<Visibility, string>> = {
  followers: "Your connections. For pictures, followers who are not connections still see your built avatar.",
};

/** Who sees my uploaded picture (audit P2-7), with the same compact control and explainer sheet as profile fields.
 * Optimistic: the choice shows at once and rolls back with a toast if the server refuses it. */
export function PhotoVisibilityControl({ userId }: { userId: string }) {
  const state = useApi(() => avatars.photoVisibility());
  const [value, setValue] = useState<Visibility | null>(null);
  const [busy, setBusy] = useState(false);
  if (state.error) return <p className="small muted">Could not load who sees your picture. <button type="button" className="btn btn-ghost btn-sm" onClick={state.reload}>Try again</button></p>;
  if (!state.data) return <Skeleton variant="field" count={1} label="Loading picture visibility" />;
  const current = value ?? state.data.photo_visibility;

  async function change(v: Visibility) {
    const prev = current;
    setValue(v);
    setBusy(true);
    try {
      const r = await avatars.setPhotoVisibility(v);
      setValue(r.photo_visibility);
      forgetMember(userId);
      toast({ message: "Saved. Your picture follows the new setting.", tone: "success" });
    } catch (e) {
      setValue(prev);
      toast({ message: e instanceof Error && e.message ? e.message : "Could not change who sees your picture. Try again.", tone: "error" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="avb-vis">
      <VisibilitySelect id="avb-photo-vis" label="your picture" value={current} onChange={(v) => void change(v)} compact disabled={busy}
        levelText={PICTURE_LEVELS}
        sheetNote="Anyone who may not see your picture sees your built avatar instead. New pictures start as visible to your connections only, until you change this." />
      <p className="small muted avb-vis-note">
        New pictures are visible to your connections only until you change this. Everyone else sees your built avatar.
      </p>
    </div>
  );
}
