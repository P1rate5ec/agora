"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { score, type ScoreInfo, type ScoreSide } from "@/lib/api/score";
import { groups } from "@/lib/api/groups";
import { useApi } from "@/lib/useApi";
import { SegmentedControl, Select } from "@/components/kit";
import { Async } from "@/components/ui";
import { ActionError, useAction } from "@/components/trustchecks/parts";
import { InviteLink, MySide, PartyPicker, type Party } from "@/components/trustchecks/PartyPicker";
import { emptyRow, NumberRows, toFields, type NumberRow } from "./NumberRows";

const CURRENCIES = ["EUR", "USD", "GBP", "CHF"];

export function ScoreNew({ info, linked }: { info: ScoreInfo; linked: Party | null }) {
  const router = useRouter();
  // Any member may suggest one; an admin of the group then has to agree before the other side hears of it.
  const mine = useApi(async () => (await groups.mine()).filter((g) => g.status === "open"), []);
  const [side, setSide] = useState<ScoreSide>("model");
  const [own, setOwn] = useState("");
  const [picked, setPicked] = useState<Party | null>(null);
  const [useLink, setUseLink] = useState(true);
  const other = picked ?? (useLink ? linked : null);
  const [title, setTitle] = useState("");
  const [measures, setMeasures] = useState("");
  const [rows, setRows] = useState<NumberRow[]>([emptyRow()]);
  const [visibility, setVisibility] = useState<"parties" | "public">("parties");
  const [price, setPrice] = useState("");
  const [currency, setCurrency] = useState("EUR");
  const { busy, error, act, setError } = useAction();

  async function send() {
    const metrics = measures.split("\n").map((m) => m.trim()).filter(Boolean);
    const sheet = toFields(rows);
    if (!own) return setError("Choose your group.");
    if (!other) return setError("Choose the other group.");
    if (!title.trim()) return setError("Give it a title.");
    if (!metrics.length) return setError("Say what is measured, one thing on each line.");
    if (metrics.length > 12 || metrics.some((m) => m.length > 80)) return setError("Use at most 12 lines of up to 80 characters for what is measured.");
    if ("problem" in sheet) return setError(sheet.problem);
    const minor = price.trim() ? Math.round(Number(price.replace(",", ".")) * 100) : 0;
    if (!Number.isFinite(minor) || minor < 0) return setError("The price is not a number.");
    await act(async () => {
      const p = await score.propose({
        model_group_id: side === "model" ? own : other.id, data_group_id: side === "model" ? other.id : own, title: title.trim(), metrics,
        sheet_schema: { fields: sheet.fields }, visibility, price_minor: info.payments ? minor : 0, currency,
      });
      router.push(`/score/${encodeURIComponent(p.id)}`);
    });
  }

  const admins = (mine.data ?? []).filter((g) => g.my_role === "admin");
  const isAdmin = admins.some((g) => g.id === own);
  return (
    <Async state={mine} skeleton="field">
      {(all) => all.length === 0 ? <p className="muted">You need to be in a group first: a score is always between two groups.</p> : (
        <form className="card stack" onSubmit={(e) => { e.preventDefault(); void send(); }}>
          <ol className="small muted" style={{ margin: 0, paddingLeft: 20 }}>
            <li>Both groups agree on which numbers may come out.</li>
            <li>One adds the model and its scoring program, the other adds the data. Neither sees the other&apos;s files.</li>
            <li>The program runs in a closed room. Both groups sign, and then the numbers open for both at once.</li>
          </ol>
          <div className="field"><span className="small" aria-hidden>What does your group bring?</span><SegmentedControl label="What does your group bring?" value={side} onChange={(v) => setSide(v as ScoreSide)} options={[{ value: "model", label: "The model" }, { value: "data", label: "The data" }]} /></div>
          <div className="field"><label htmlFor="sc-own">Your group</label><MySide id="sc-own" mine={all} value={own} onChange={setOwn} />
            {own && !isAdmin && <p className="small muted">You are not an admin there, so one of its admins has to agree before the other group hears of it.</p>}</div>
          <div className="field"><label htmlFor="sc-other">{side === "model" ? "The group with the data" : "The group with the model"}</label>
            <PartyPicker id="sc-other" value={other} onChange={(p) => { setPicked(p); if (!p) setUseLink(false); }} /></div>
          <div className="field"><label htmlFor="sc-title">Title</label><input id="sc-title" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} placeholder="Rainfall model on last year's stations" /></div>
          <div className="field"><label htmlFor="sc-what">What is measured (one on each line)</label>
            <textarea id="sc-what" rows={3} value={measures} onChange={(e) => setMeasures(e.target.value)} placeholder={"Share of stations predicted right\nFalse alarms in 2025"} /></div>
          <NumberRows rows={rows} onChange={setRows} maxRows={info.max_fields} maxDecimals={info.max_decimals} />
          <div className="field"><span className="small" aria-hidden>Who may see the signed sheet?</span><SegmentedControl label="Who may see the signed sheet?" value={visibility} onChange={(v) => setVisibility(v as "parties")} options={[{ value: "parties", label: "Both groups" }, { value: "public", label: "Anyone" }]} />
            {visibility === "public" && <p className="small muted">After both groups sign, anyone with the link can read the numbers.</p>}</div>
          {info.payments && (
            <>
              <div className="row" style={{ alignItems: "flex-end" }}>
                <div className="field" style={{ flex: "1 1 120px", minWidth: 0 }}><label htmlFor="sc-price">Price (optional)</label><input id="sc-price" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} placeholder="0.00" /></div>
                <div className="field" style={{ flex: "1 1 120px", minWidth: 0 }}><label htmlFor="sc-cur">Currency</label><Select id="sc-cur" value={currency} onChange={setCurrency} options={CURRENCIES.map((c) => ({ value: c, label: c }))} /></div>
              </div>
              {price.trim() !== "" && <p className="notice">The model&apos;s side pays the admin who approves for the data&apos;s group, as a person. Agora does not pass money on to a group.</p>}
            </>
          )}
          <ActionError error={error} />
          <div className="row"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Sending…" : "Propose this score"}</button></div>
          <InviteLink path="/score" mine={admins} />
        </form>
      )}
    </Async>
  );
}
