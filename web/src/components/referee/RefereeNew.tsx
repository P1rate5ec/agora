"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { getSession } from "@/lib/auth/session";
import { referee, type RefereeInfo } from "@/lib/api/referee";
import { ActionError, useAction } from "@/components/trustchecks/parts";
import { InviteLink, MySide, PartyPicker, useMyGroups, type Party } from "@/components/trustchecks/PartyPicker";
import { QuestionRows, useQuestions } from "./QuestionRows";

export function RefereeNew({ info, linked }: { info: RefereeInfo; linked: Party | null }) {
  const router = useRouter();
  const mine = useMyGroups();
  const [as, setAs] = useState("me");
  const [picked, setPicked] = useState<Party | null>(null);
  const [useLink, setUseLink] = useState(true);
  const other = picked ?? (useLink ? linked : null);
  const [purpose, setPurpose] = useState("");
  const q = useQuestions([]);
  const { busy, error, act, setError } = useAction();

  async function send() {
    if (!other) return setError("Choose the other side first.");
    if (!q.filled.length) return setError("Write at least one question.");
    await act(async () => {
      if (!(await q.check())) throw new Error("Please change the marked questions.");
      const s = await referee.propose(as === "me" ? { kind: "user", id: getSession()?.userId ?? "" } : { kind: "group", id: as }, { kind: other.kind, id: other.id }, q.filled, purpose.trim());
      router.push(`/forgetful-referee/${encodeURIComponent(s.session_id)}`);
    });
  }

  return (
    <form className="card stack" onSubmit={(e) => { e.preventDefault(); void send(); }}>
      <ol className="small muted" style={{ margin: 0, paddingLeft: 20 }}>
        <li>You both agree on the exact questions.</li>
        <li>Each side adds its own text. The other side never sees it.</li>
        <li>The referee answers yes, no or cannot say, once. Then both texts are erased.</li>
      </ol>
      <div className="field"><label htmlFor="ref-as">You take part as</label><MySide id="ref-as" allowMe mine={mine.data ?? []} value={as} onChange={setAs} /></div>
      <div className="field"><label htmlFor="ref-with">The other side</label>
        <PartyPicker id="ref-with" people value={other} onChange={(p) => { setPicked(p); if (!p) setUseLink(false); }} />
      </div>
      <QuestionRows q={q} info={info} />
      <div className="field"><label htmlFor="ref-purpose">What is this for? (optional, the other side reads it)</label>
        <textarea id="ref-purpose" rows={2} maxLength={1000} value={purpose} onChange={(e) => setPurpose(e.target.value)} />
      </div>
      <p className="notice">An answer is a strong hint, not proof: a side can leave things out of its text or word it to mislead. After a check, you wait {info.cooldown_days} days before asking the same side again.</p>
      <ActionError error={error} />
      <div className="row"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Sending…" : "Propose this check"}</button></div>
      <InviteLink path="/forgetful-referee" mine={mine.data ?? []} />
    </form>
  );
}
