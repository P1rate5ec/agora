"use client";
// What someone who was asked (or found the request on the board) can do: help, say no, or suggest someone who may know.
import { useState } from "react";
import { BottomSheet, Select } from "@/components/kit";
import { ConfirmButton } from "@/components/Confirm";
import { requests } from "@/lib/api";
import { missingpiece, type PieceRequest } from "@/lib/api/missingpiece";
import { useApi } from "@/lib/useApi";
import { useAct } from "./common";

export function AnswerActions({ r, onChange, compact = false }: { r: PieceRequest; onChange: () => void; compact?: boolean }) {
  const [sheet, setSheet] = useState<"help" | "refer" | null>(null);
  const [busy, act] = useAct();
  const me = r.my_status ?? null;
  const size = compact ? "btn-sm" : "";
  if (r.status !== "open" || me === "withdrawn") return null;
  const done = async (fn: () => Promise<unknown>, msg: string) => {
    if (await act(fn, msg)) { setSheet(null); onChange(); }
  };
  return (
    <div className="mp-acts">
      {me !== "helping" && (
        <button type="button" className={`btn btn-primary ${size}`} disabled={busy} onClick={() => setSheet("help")}>
          {me === "declined" || me === "referred" ? "I can help after all" : "I can help"}
        </button>
      )}
      {me === "helping" && !compact && <button type="button" className="btn" onClick={() => setSheet("help")}>Change my note</button>}
      {me === "pinged" && (
        <button type="button" className={`btn ${size}`} disabled={busy}
          onClick={() => done(() => missingpiece.respond(r.id, "decline"), "Thanks. They see how many said no, not who.")}>Not for me</button>
      )}
      {me && <button type="button" className={`btn btn-ghost ${size}`} disabled={busy} onClick={() => setSheet("refer")}>Suggest someone</button>}
      {me === "helping" && !compact && (
        <ConfirmButton label="Take my offer back" className="" yesLabel="Take it back" question="You cannot offer again for this request. Take it back?"
          onConfirm={() => done(() => missingpiece.respond(r.id, "decline"), "Your offer is gone from their list.")} />
      )}
      <HelpSheet key={`h${r.my_note ?? ""}`} open={sheet === "help"} r={r} busy={busy} onClose={() => setSheet(null)}
        onSend={(note) => done(() => missingpiece.respond(r.id, "help", note), me === "helping" ? "Note saved." : "Thank you. They can now see your offer.")} />
      {sheet === "refer" && <ReferSheet r={r} busy={busy} onClose={() => setSheet(null)}
        onSend={(uid, name) => done(() => missingpiece.refer(r.id, uid), `We asked ${name}.`)} />}
    </div>
  );
}

function HelpSheet({ open, r, busy, onClose, onSend }: {
  open: boolean; r: PieceRequest; busy: boolean; onClose: () => void; onSend: (note: string) => void;
}) {
  const [note, setNote] = useState(r.my_note ?? "");
  const id = `mp-help-${r.id}`;
  return (
    <BottomSheet open={open} onClose={onClose} title="Offer to help" width={520}
      description={`${r.author_name ?? "The author"} sees your name and this note, and can then send you a connect request or invite you to a group.`}
      footer={<div className="mp-acts"><button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
        <button type="submit" form={id} className="btn btn-primary" disabled={busy}>{busy ? "Sending…" : r.my_status === "helping" ? "Save note" : "Offer to help"}</button></div>}>
      <form id={id} onSubmit={(e) => { e.preventDefault(); onSend(note); }}>
        <div className="field">
          <label htmlFor={`${id}-n`}>Note (optional)</label>
          <textarea id={`${id}-n`} rows={4} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)}
            placeholder="What you could do, or a first idea" />
        </div>
      </form>
    </BottomSheet>
  );
}

function ReferSheet({ r, busy, onClose, onSend }: { r: PieceRequest; busy: boolean; onClose: () => void; onSend: (userId: string, name: string) => void }) {
  const people = useApi(() => requests.connections(), []);
  const [who, setWho] = useState("");
  const options = (people.data ?? []).filter((p) => p.user_id !== r.author_id).map((p) => ({ value: p.user_id, label: p.display_name }));
  const id = `mp-refer-${r.id}`;
  return (
    <BottomSheet open onClose={onClose} title="Suggest someone" width={520}
      description="Pick one of your connections. We ask them the same way we asked you, if they accept such questions."
      footer={<div className="mp-acts"><button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
        <button type="submit" form={id} className="btn btn-primary" disabled={busy || !who}>{busy ? "Asking…" : "Ask them"}</button></div>}>
      <form id={id} onSubmit={(e) => { e.preventDefault(); if (who) onSend(who, options.find((o) => o.value === who)?.label ?? "them"); }}>
        {people.error ? <p className="mp-err" role="alert">Your connections did not load. Close this and try again.</p>
          : people.data && !options.length ? <p className="muted">You have no connections to suggest yet.</p>
            : <div className="field"><label htmlFor={`${id}-w`}>Who may know?</label>
              <Select id={`${id}-w`} value={who} onChange={setWho} options={options} placeholder={people.loading ? "Loading…" : "Choose a person"} />
              <span className="hint">They see the whole request and that you suggested them.</span></div>}
      </form>
    </BottomSheet>
  );
}
