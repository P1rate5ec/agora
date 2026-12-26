"use client";
import { useState } from "react";
import { Async } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { Select } from "@/components/kit/Select";
import { business, CATEGORY_LABEL, type Category } from "@/lib/api/business";
import { useApi } from "@/lib/useApi";
import { ChatLink } from "./MemberSide";
import { ActionNote, useAction } from "./useAction";
import s from "./business.module.css";
import { ReportContent } from "@/components/ReportContent";

/** Write an intro request to one person, named by a raised hand or by their profile. */
export function IntroForm({ slug, target, onSent, label = "Intro request" }: {
  slug: string; target: { hand_id?: string; user_id?: string }; onSent?: () => void; label?: string;
}) {
  const [category, setCategory] = useState<Category>("research_partnership");
  const [message, setMessage] = useState("");
  const act = useAction();
  const id = `intro-${slug}-${target.hand_id ?? target.user_id}`;
  return (
    <form className="stack" aria-label={label} onSubmit={(e) => {
      e.preventDefault();
      void act.run(async () => {
        await business.sendIntro(slug, { category, message, ...target });
        setMessage("");
        onSent?.();
      }, "Sent. You will be told if they accept.");
    }}>
      <div className="field"><label htmlFor={`${id}-cat`}>About</label>
        <Select id={`${id}-cat`} value={category} onChange={(v) => setCategory(v as Category)} options={(Object.keys(CATEGORY_LABEL) as Category[]).map((c) => ({ value: c, label: CATEGORY_LABEL[c] }))} /></div>
      <div className="field"><label htmlFor={`${id}-msg`}>Message (at least 20 characters)</label>
        <textarea id={`${id}-msg`} required minLength={20} maxLength={2000} rows={3} value={message} onChange={(e) => setMessage(e.target.value)} />
        <span className="hint">Counts against this month&rsquo;s intro requests. Only people who chose to get this kind of request receive it, and you are not told whether it arrived.</span></div>
      <ActionNote error={act.error} note={act.note} />
      <div><button className="btn btn-sm btn-primary" type="submit" disabled={act.busy}>Send intro request</button></div>
    </form>
  );
}

export function OrgHands({ slug, paid, onSent }: { slug: string; paid: boolean; onSent: () => void }) {
  const hands = useApi(() => business.hands(slug), [slug]);
  const act = useAction();
  const [writing, setWriting] = useState<string | null>(null);
  const answer = async (id: string, accept: boolean) => { await act.run(async () => { await business.answerHand(id, accept); hands.reload(); }); };
  return (
    <Async state={hands} empty={(d) => d.length === 0} emptyState={<p className="muted small">No one has raised a hand yet. Post a brief that says clearly what you need.</p>}>
      {(items) => (
        <div className="stack">
          {items.map((h) => (
            <article key={h.id} className={s.brief} aria-label={`Raised hand from ${h.member.pen_name}`}>
              <div className={s.meta}>{h.member.pen_name}{h.member.badges.length ? ` · ${h.member.badges.join(", ")}` : ""} · {h.status === "pending" ? "waiting for you" : h.status}</div>
              <div className={s.meta}>On: {h.brief}</div>
              {h.note && <p className="small" style={{ margin: "var(--space-1) 0" }}>{h.note}</p>}
              <div className="row">
                {h.status === "pending" && (
                  <>
                    <ConfirmButton label="Accept" danger={false} yesLabel="Accept and open a chat" question="Open a direct chat with this person?" onConfirm={() => answer(h.id, true)} />
                    <ConfirmButton label="Decline" yesLabel="Decline" question="Decline? They will be told." onConfirm={() => answer(h.id, false)} />
                  </>
                )}
                <ChatLink id={h.conversation_id} />
                <ReportContent surface="business:interest" id={h.id} what="this note" />
                {paid && h.status !== "pending" && writing !== h.id && (
                  <button type="button" className="btn btn-sm btn-ghost" onClick={() => setWriting(h.id)}>Send an intro request</button>
                )}
              </div>
              {writing === h.id && <IntroForm slug={slug} target={{ hand_id: h.id }} label={`Intro request to ${h.member.pen_name}`} onSent={onSent} />}
            </article>
          ))}
          <ActionNote error={act.error} note={act.note} />
        </div>
      )}
    </Async>
  );
}

export function SentIntros({ slug, version }: { slug: string; version: number }) {
  const st = useApi(() => business.sentIntros(slug), [slug, version]);
  return (
    <Async state={st} empty={(d) => d.length === 0} emptyState={<p className="muted small">No intro requests sent yet. Send one from a raised hand, or from a member&rsquo;s profile.</p>}>
      {(rows) => (
        <ul className="stack" style={{ listStyle: "none", padding: 0 }} aria-label="Intro requests sent">
          {rows.map((r) => (
            <li key={r.id} className={s.brief}>
              <div className={s.meta}>{CATEGORY_LABEL[r.category]}{r.to ? ` · to ${r.to}` : ""} · {r.status === "accepted" ? "accepted" : "sent"}</div>
              <p className="small" style={{ margin: "var(--space-1) 0" }}>{r.message}</p>
              <ChatLink id={r.conversation_id} />
            </li>
          ))}
        </ul>
      )}
    </Async>
  );
}
