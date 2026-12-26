"use client";
import Link from "next/link";
import { useState } from "react";
import { Async } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { dmUrl } from "@/lib/chatLinks";
import { business, CATEGORY_LABEL, type Category, type MyBusiness } from "@/lib/api/business";
import { useApi } from "@/lib/useApi";
import { ActionNote, useAction } from "./useAction";
import s from "./business.module.css";
import { ReportContent } from "@/components/ReportContent";

export function ChatLink({ id }: { id: string | null }) {
  return id ? <a className="btn btn-sm" href={dmUrl(id)} target="_blank" rel="noreferrer">Open the chat</a> : null;
}

/** The member's consent controls. Off by default: no row means no contact. */
export function ContactSettings({ me, onChange }: { me: MyBusiness; onChange: () => void }) {
  const [cats, setCats] = useState<Category[]>(me.optin.categories);
  const act = useAction();
  const toggle = (c: Category) => setCats((x) => (x.includes(c) ? x.filter((y) => y !== c) : [...x, c]));
  const save = () => act.run(async () => { await business.setOptIn({ categories: cats, paused: false }); onChange(); }, "Saved.");
  const stop = () => act.run(async () => { await business.stopAll(); setCats([]); onChange(); }, "All business intros stopped.");
  return (
    <div className="stack">
      <fieldset>
        <legend>Organisations may send me intro requests about</legend>
        <div className={s.chips}>
          {(Object.keys(CATEGORY_LABEL) as Category[]).map((c) => (
            <label key={c} className={s.chip}><input type="checkbox" checked={cats.includes(c)} onChange={() => toggle(c)} />{CATEGORY_LABEL[c]}</label>
          ))}
        </div>
        <p className="hint small muted" style={{ marginTop: "var(--space-2)" }}>
          Off unless you tick something. Organisations can never search for you or see these settings; a request you did not opt in to is simply refused.
        </p>
      </fieldset>
      <div className="row">
        <button type="button" className="btn btn-primary btn-sm" disabled={act.busy} onClick={save}>Save</button>
        <button type="button" className="btn btn-danger btn-sm" disabled={act.busy} onClick={stop}>Stop all business intros</button>
      </div>
      <ActionNote error={act.error} note={act.note} />
      {!!me.optin.muted?.length && (
        <ul className="stack" style={{ listStyle: "none", padding: 0 }} aria-label="Muted organisations">
          {me.optin.muted.map((o) => (
            <li key={o.slug} className="spread">
              <span className="small">{o.name} <span className="muted">(muted)</span></span>
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => act.run(async () => { await business.mute(o.slug, false); onChange(); })}>Unmute</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function Intros({ me, onChange }: { me: MyBusiness; onChange: () => void }) {
  const act = useAction();
  if (me.intros.length === 0) return <p className="muted small">No intro requests.</p>;
  return (
    <div className="stack">
      {me.intros.map((i) => (
        <article key={i.id} className={s.brief} aria-label={`Intro from ${i.org}`}>
          <div className={s.meta}>
            {i.slug ? <Link href={`/business/${i.slug}`}>{i.org}</Link> : i.org}{i.verified ? " ✓ verified" : ""} · {CATEGORY_LABEL[i.category]} · {i.status}
          </div>
          <p className="small" style={{ margin: "var(--space-1) 0" }}>{i.message}</p>
          <div className="row">
            {i.status === "pending" && i.open && (
              <ConfirmButton label="Accept" danger={false} yesLabel="Accept and open a chat" disabled={act.busy}
                question="A direct chat opens and they will see your name as it appears in chat."
                onConfirm={async () => { await act.run(async () => { await business.answerIntro(i.id, true); onChange(); }); }} />
            )}
            {i.status === "pending" && (
              <button type="button" className="btn btn-sm" disabled={act.busy} onClick={() => act.run(async () => { await business.answerIntro(i.id, false); onChange(); })}>Decline</button>
            )}
            {i.status === "pending" && !i.open && <span className="small muted">This request is no longer open.</span>}
            <ChatLink id={i.conversation_id} />
            <ReportContent surface="business:intro" id={i.id} what="this intro request" />
            {i.slug && !me.optin.muted?.some((o) => o.slug === i.slug) && (
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => act.run(async () => { await business.mute(i.slug!, true); onChange(); })}>Mute {i.org}</button>
            )}
          </div>
        </article>
      ))}
      <ActionNote error={act.error} note={act.note} />
    </div>
  );
}

export function MyHands({ me, onChange }: { me: MyBusiness; onChange: () => void }) {
  const act = useAction();
  if (me.hands.length === 0) return <p className="muted small">You have not raised your hand on any brief.</p>;
  const WORDS: Record<string, string> = { pending: "waiting for their answer", accepted: "accepted", declined: "declined" };
  return (
    <ul className="stack" style={{ listStyle: "none", padding: 0 }} aria-label="Your raised hands">
      {me.hands.map((h) => (
        <li key={h.id} className="spread">
          <span className="small">
            {h.brief} · {h.slug ? <Link href={`/business/${h.slug}`}>{h.org}</Link> : h.org} <span className="muted">({WORDS[h.status] ?? h.status})</span>
          </span>
          <span className="row">
            <ChatLink id={h.conversation_id} />
            <ConfirmButton label="Withdraw" yesLabel="Withdraw" question="Take back your hand and your note?"
              onConfirm={async () => { await act.run(async () => { await business.withdrawHand(h.id); onChange(); }); }} />
          </span>
        </li>
      ))}
      <ActionNote error={act.error} note={act.note} />
    </ul>
  );
}

export function MemberSide() {
  const st = useApi(() => business.me());
  return (
    <Async state={st}>
      {(me) => (
        <div className="stack">
          <h3 className="small muted" style={{ margin: 0 }}>Intro requests</h3>
          <Intros me={me} onChange={st.reload} />
          <h3 className="small muted" style={{ margin: "var(--space-4) 0 0" }}>Your raised hands</h3>
          <MyHands me={me} onChange={st.reload} />
          <h3 className="small muted" style={{ margin: "var(--space-4) 0 0" }}>Your contact settings</h3>
          <ContactSettings me={me} onChange={st.reload} />
        </div>
      )}
    </Async>
  );
}

export function MyOrgs({ me, onChange }: { me: MyBusiness; onChange: () => void }) {
  const act = useAction();
  if (me.orgs.length === 0) return null;
  const answer = (id: string, accept: boolean) => act.run(async () => { await business.answerSeat(id, accept); onChange(); });
  return (
    <>
      <ul className="stack" style={{ listStyle: "none", padding: 0 }} aria-label="Your organisations">
        {me.orgs.map((o) => (
          <li key={o.seat_id} className="spread">
            <Link href={`/business/${o.slug}`}>{o.name}</Link>
            <span className={s.meta}>{o.role}{o.accepted ? "" : " (invite waiting for you)"}{o.status === "suspended" ? " · suspended" : ""}</span>
            {!o.accepted && (
              <span className="row">
                <button type="button" className="btn btn-sm btn-primary" disabled={act.busy} onClick={() => answer(o.seat_id, true)}>Accept seat</button>
                <button type="button" className="btn btn-sm" disabled={act.busy} onClick={() => answer(o.seat_id, false)}>Decline</button>
              </span>
            )}
          </li>
        ))}
      </ul>
      <ActionNote error={act.error} note={act.note} />
    </>
  );
}
