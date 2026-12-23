"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { avatars, type AvatarCatalogue, type AvatarSlot, type AvatarSpec, type MyAvatar } from "@/lib/api/avatars";
import { forgetMember, useFlair, usePhotoUrl } from "@/lib/members";
import { useApi } from "@/lib/useApi";
import { youngerMembersOpen } from "@/lib/config";
import { Async } from "../ui";
import { toast, useEdgeFade } from "../kit";
import { ConfirmButton } from "../Confirm";
import "@/styles/profile.css";
import { AvatarArt } from "./AvatarArt";
import { rankName } from "../rank/CosmicBadge";
import { PhotoVisibilityControl } from "./PhotoVisibility";

const ACCEPT = ["image/jpeg", "image/png", "image/webp", "image/gif"];
const MAX_BYTES = 8 * 1024 * 1024;
const COLOR_SLOTS = new Set(["bg", "skin", "hair_color", "top_color"]);

/** Reddit-style avatar builder (pick parts, see it live) plus an optional uploaded picture. */
export function AvatarBuilder() {
  const state = useApi(() => Promise.all([avatars.me(), avatars.catalogue()]));
  return <Async state={state} skeleton="card" skeletonCount={2}>{([me, cat]) => <Editor me={me} cat={cat} />}</Async>;
}

function Editor({ me: initial, cat }: { me: MyAvatar; cat: AvatarCatalogue }) {
  const [me, setMe] = useState(initial);
  const [spec, setSpec] = useState<AvatarSpec>(initial.spec);
  const [slot, setSlot] = useState(cat.slots[0]?.id ?? "bg");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const dirty = JSON.stringify(spec) !== JSON.stringify(me.spec);
  const current = cat.slots.find((s) => s.id === slot) ?? cat.slots[0]!;
  // M54: the same rank as the badge next to your name (reputation flair), not a second source.
  const flair = useFlair(me.user_id);
  const { ref: tabsRef, fade: tabsFade, onScroll: tabsScroll } = useEdgeFade<HTMLDivElement>();

  async function run(fn: () => Promise<MyAvatar>, done: string) {
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      const next = await fn();
      setMe(next);
      setSpec(next.spec);
      forgetMember(next.user_id);
      setMsg(done);
      toast({ message: done, tone: "success" });
    } catch (e) {
      const m = e instanceof Error ? e.message : "Something went wrong. Try again.";
      setErr(m);
      toast({ message: m, tone: "error" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="avb">
      <section className="card stack avb-preview" aria-labelledby="avb-prev-h">
        <h2 id="avb-prev-h" className="sr-only">Preview</h2>
        <div className="avb-stage">
          <AvatarArt spec={spec} size={176} label="Your avatar preview" />
        </div>
        <div className="row" style={{ justifyContent: "center" }}>
          {!dirty && me.mode === "builder" ? (
            // Nothing to save: a quiet status, not a disabled button that looks like an action (design review).
            <span className="avb-saved small muted"><span aria-hidden="true">✓</span> Saved</span>
          ) : (
            <button className="btn btn-primary btn-sm" disabled={busy}
              onClick={() => void run(() => avatars.saveBuilder(spec, true), "Avatar saved. It now shows next to your name.")}>
              {me.mode === "photo" ? "Use this avatar" : "Save avatar"}
            </button>
          )}
          {dirty && <button className="btn btn-sm btn-ghost" disabled={busy} onClick={() => setSpec(me.spec)}>Undo changes</button>}
        </div>
        <p role="status" className="small muted" style={{ margin: 0, textAlign: "center" }}>{msg}</p>
        {err && <p role="alert" className="small alert-error" style={{ margin: 0 }}>{err}</p>}
      </section>

      <section className="card stack avb-parts" aria-labelledby="avb-parts-h">
        <h2 id="avb-parts-h" className="gh">Build</h2>
        <div className="avb-tabs kit-hscroll" role="tablist" aria-label="Avatar parts" ref={tabsRef} data-fade={tabsFade} onScroll={tabsScroll}>
          {cat.slots.map((s) => (
            <button key={s.id} role="tab" id={`avb-tab-${s.id}`} aria-selected={s.id === current.id}
              aria-controls="avb-panel" className={`btn btn-sm${s.id === current.id ? " btn-primary" : " btn-ghost"}`}
              onClick={(e) => { setSlot(s.id); e.currentTarget.scrollIntoView?.({ block: "nearest", inline: "nearest" }); }}>{s.label}</button>
          ))}
        </div>
        <div id="avb-panel" role="tabpanel" aria-labelledby={`avb-tab-${current.id}`}>
          <Options slot={current} spec={spec} onPick={(id) => setSpec({ ...spec, [current.id]: id })} />
        </div>
        <p className="small muted" style={{ margin: 0 }}>
          Your rank is {flair ? `${flair.tier} · ${flair.level}` : rankName(me.step)}. Sky objects and a few extras unlock as you climb
          the <Link href="/reputation">cosmic ladder</Link>.
        </p>
      </section>

      <PhotoSection me={me} busy={busy} run={run} />
    </div>
  );
}

function Options({ slot, spec, onPick }: { slot: AvatarSlot; spec: AvatarSpec; onPick: (id: string) => void }) {
  const color = COLOR_SLOTS.has(slot.id);
  return (
    <div className={color ? "avb-swatches" : "avb-options"} role="radiogroup" aria-label={slot.label}>
      {slot.options.map((o) => {
        const on = spec[slot.id] === o.id;
        const locked = o.locked;
        const unlock = locked && o.min_step ? `Unlocks at ${rankName(o.min_step).split(" · ")[0]}` : "";
        return (
          <button key={o.id} type="button" role="radio" aria-checked={on} disabled={locked}
            className={`avb-opt${on ? " is-on" : ""}${locked ? " is-locked" : ""}`}
            title={locked ? `${o.label}: ${unlock}` : o.label} onClick={() => onPick(o.id)}>
            {color ? <span className="avb-swatch" style={{ background: o.color }} aria-hidden="true" />
              : <AvatarArt spec={{ ...spec, [slot.id]: o.id }} size={56} />}
            <span className="small">{o.label}</span>
            {locked && <span className="small muted">{unlock}</span>}
          </button>
        );
      })}
    </div>
  );
}

function PhotoSection({ me, busy, run }: { me: MyAvatar; busy: boolean; run: (fn: () => Promise<MyAvatar>, done: string) => Promise<void> }) {
  const input = useRef<HTMLInputElement>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const photo = usePhotoUrl(me.has_photo ? me.photo_url : null);
  const [local, setLocal] = useState<string | null>(null);
  useEffect(() => () => { if (local) URL.revokeObjectURL(local); }, [local]);

  const [fileErr, setFileErr] = useState<string | null>(null);
  async function pick(file: File | undefined) {
    if (!file) return;
    setFileErr(null);
    if (!ACCEPT.includes(file.type)) return reject("That file is not a JPEG, PNG, WebP or GIF picture.");
    if (file.size > MAX_BYTES) return reject("That picture is larger than 8 MB. Choose a smaller one.");
    setLocal(URL.createObjectURL(file));
    await run(async () => {
      try {
        return await avatars.uploadPhoto(file, setProgress);
      } finally {
        setProgress(null);
        if (input.current) input.current.value = "";
      }
    }, "Picture uploaded. It now shows next to your name.");
  }

  function reject(m: string) {
    setFileErr(m);
    if (input.current) input.current.value = "";
  }

  const shown = me.has_photo ? (photo ?? local) : null;
  return (
    <section className="card stack avb-photo" aria-labelledby="avb-photo-h">
      <h2 id="avb-photo-h" className="gh">Your own picture</h2>
      <p className="small muted" style={{ margin: 0 }}>
        JPEG, PNG, WebP or GIF up to 8 MB. Agora crops it to a square and removes everything hidden in the file
        (location, camera details and other metadata) before saving it. Choose below who may see it.
      </p>
      {me.photo_removed_reason && (
        <p role="alert" className="alert small">A moderator removed your picture: {me.photo_removed_reason}</p>
      )}
      <div className="row" style={{ alignItems: "center" }}>
        {/* eslint-disable-next-line @next/next/no-img-element -- a blob: URL (local preview or fetched with the token) */}
        {shown ? <img src={shown} alt="Your uploaded picture" width={88} height={88} className={`avb-photo-img${progress !== null ? " is-uploading" : ""}`} />
          : <span className="avb-photo-none" aria-hidden="true">+</span>}
        <div className="stack" style={{ gap: 8 }}>
          <label className="btn btn-sm btn-primary" htmlFor="avb-file" aria-disabled={busy}>
            {me.has_photo ? "Replace picture" : "Upload a picture"}
          </label>
          <input ref={input} id="avb-file" type="file" accept="image/jpeg,image/png,image/webp,image/gif" className="sr-only"
            disabled={busy} onChange={(e) => void pick(e.target.files?.[0])} />
          {me.has_photo && me.mode !== "photo" && (
            <button className="btn btn-sm" disabled={busy}
              onClick={() => void run(() => avatars.setMode("photo"), "Your picture now shows next to your name.")}>Use my picture</button>
          )}
          {me.has_photo && (
            <ConfirmButton label="Delete picture" disabled={busy} yesLabel="Delete"
              question="Delete your picture? Your built avatar shows instead."
              onConfirm={() => run(() => avatars.deletePhoto(), "Picture deleted. Your avatar shows instead.")} />
          )}
        </div>
      </div>
      <PhotoVisibilityControl userId={me.user_id} />
      {fileErr && <p role="alert" className="small alert alert-error" style={{ margin: 0 }}>{fileErr}</p>}
      {progress !== null && <progress value={Math.round(progress * 100)} max={100} aria-label="Upload progress" style={{ width: "100%" }} />}
      <p className="small muted" style={{ margin: 0 }}>
        {me.mode === "photo" ? "Showing: your picture." : "Showing: your built avatar."}
        {youngerMembersOpen() && " For younger members, a picture shows only to people they are connected with or in a group with; everyone else sees the avatar."}
      </p>
    </section>
  );
}
