"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AskButton, ConfirmButton } from "@/components/Confirm";
import { BottomSheet } from "@/components/kit/BottomSheet";
import { SwitchRow } from "@/components/kit/Controls";
import { ErrorLine, Field, Next, SealedAt, Technical, useAct } from "@/components/evidence/parts";
import { PeoplePicker, type Person } from "@/components/evidence/PeoplePicker";
import { PublicNote } from "@/components/evidence/PublicNote";
import s from "@/components/evidence/evidence.module.css";
import { ITEM_LABEL, VISIBILITY_LABEL, titles, type IpSettings, type Licence, type Title } from "@/lib/api/ipregistry";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { ChangeCard } from "./Changes";
import { TitleState } from "./Lists";
import { NewVersion, VersionList, VisibilityEditor } from "./RecordDetail";
import { SourceForm, Sources } from "./Sources";
import { TrailView } from "./TrailView";
import { PersonTag, ShareFields, TermsFields, emptyTerms, percent, bps, shareProblem, termsProblem, toOwners, toTerms, type ShareRow, type TermsForm } from "./fields";
import { ReportContent } from "@/components/ReportContent";

type Sheet = null | "terms" | "shares" | "transfer" | "see" | "version" | "source";
interface Panel { t: Title; done: (note: string) => void }

function TermsSheet({ t, done, licences, warning }: Panel & { licences: Record<string, Licence>; warning: string }) {
  const [v, setV] = useState<TermsForm>({ ...emptyTerms, key: t.terms?.licence_key ?? "CC-BY-4.0", text: t.terms?.custom_text ?? "", field: String(t.terms?.properties.field_of_use ?? "") });
  const [read, setRead] = useState(false);
  const words = t.visibility === "public" && v.key === "custom" && !!v.text.trim();
  const { busy, error, setError, run } = useAct();
  return (
    <form className="stack" aria-label="Terms" noValidate onSubmit={(e) => { e.preventDefault(); const bad = termsProblem(v) ?? (words && !read ? "Read the note about patents and tick the box first." : null); if (bad) return setError(bad); void run(async () => { const out = await titles.setTerms(t.id, { ...toTerms(v), ...(words ? { acknowledge_disclosure: read } : {}) }); done(out.change ? "Sent to the other owners" : "Terms attached"); }); }}>
      <TermsFields value={v} onChange={setV} licences={licences} />
      {t.terms && <p className="small muted flush">New terms count from now on. What people already received under the old ones usually stays under those.</p>}
      {words && <PublicNote warning={warning} checked={read} onChange={setRead} title="Every member can read your terms" label="I have read this. Show them" />}
      <ErrorLine text={error} />
      <div><button className="btn btn-primary" disabled={busy}>Attach these terms</button></div>
    </form>
  );
}
function SharesSheet({ t, done }: Panel) {
  const [rows, setRows] = useState<ShareRow[]>(t.owners.map((o) => ({ user_id: o.user_id, name: o.display_name, percent: percent(o.share_bps), basis: o.basis })));
  const [helpers, setHelpers] = useState<Person[]>(t.contributor_ids.map((u) => ({ user_id: u, name: t.people[u] ?? "Former member" })));
  const { busy, error, setError, run } = useAct();
  return (
    <form className="stack" aria-label="Shares" noValidate onSubmit={(e) => { e.preventDefault(); const bad = shareProblem(rows); if (bad) return setError(bad); void run(async () => { const c = await titles.setOwners(t.id, toOwners(rows), helpers.map((p) => p.user_id)); done(c.status === "open" ? "Sent to the other owners" : "Shares changed"); }); }}>
      <ShareFields value={rows} onChange={setRows} groupId={t.group_id ?? undefined} />
      <PeoplePicker label="Worked on it, without a share" value={helpers} onChange={setHelpers} exclude={rows.flatMap((x) => (x.user_id ? [x.user_id] : []))} hint="They confirm the page too." />
      <p className="small muted flush">Owners who already confirmed have to agree before this changes.</p>
      <ErrorLine text={error} />
      <div><button className="btn btn-primary" disabled={busy}>Propose these shares</button></div>
    </form>
  );
}
function TransferSheet({ t, done, meId }: Panel & { meId: string }) {
  const mine = t.owners.find((o) => o.user_id === meId)?.share_bps ?? 0;
  const [to, setTo] = useState<Person[]>([]);
  const [share, setShare] = useState(percent(mine));
  const [note, setNote] = useState("");
  const { busy, error, setError, run } = useAct();
  return (
    <form className="stack" aria-label="Give a share" noValidate onSubmit={(e) => {
      e.preventDefault();
      const n = bps(share);
      if (!to[0]) return setError("Choose who gets it.");
      if (!(n > 0 && n <= mine)) return setError(`Choose more than 0 and at most ${percent(mine)}%.`);
      void run(async () => { await titles.transfer(t.id, to[0]!.user_id, n, note.trim()); done("Offered. Nothing moves until they agree"); });
    }}>
      <PeoplePicker label="To whom" value={to} onChange={setTo} max={1} exclude={[meId]} />
      <Field id="tr-share" label="How much, in percent" hint={`You have ${percent(mine)}%.`}><input id="tr-share" type="text" inputMode="decimal" value={share} onChange={(e) => setShare(e.target.value)} style={{ maxWidth: 140 }} aria-describedby="tr-share-hint" /></Field>
      <Field id="tr-note" label="Message (optional)"><input id="tr-note" type="text" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      <p className="small muted flush">This changes what the page says. If money is involved, use a deal. A page on Agora alone may not be enough to transfer legal rights.</p>
      <ErrorLine text={error} />
      <div><button className="btn btn-primary" disabled={busy}>Offer this share</button></div>
    </form>
  );
}

export function TitleDetail({ t, settings, meId, reload }: { t: Title; settings: IpSettings; meId: string; reload: () => void }) {
  const router = useRouter();
  const [sheet, setSheet] = useState<Sheet>(null);
  const [note, setNote] = useState<string | null>(null);
  const changes = useApi(() => titles.changes(t.id), [t.id]);
  const licences = useApi(() => titles.licences().then((x) => x.licences), [], { key: ["ip", "licences"] });
  const { busy, error, run } = useAct();
  const refresh = () => { reload(); changes.reload(); };
  const done = (text: string) => { setSheet(null); setNote(text); refresh(); };
  const act = (fn: () => Promise<unknown>, text: string) => run(fn, text).then((ok) => { if (ok) refresh(); });
  const open = (changes.data?.changes ?? []).filter((c) => c.status === "open");
  const me = t.owners.some((o) => o.user_id === meId);
  const canDelete = t.is_creator && t.cosigned_by.every((u) => u === meId) && t.status !== "disputed";
  return (
    <div className="stack">
      {note && <p className="alert" role="status">{note}.</p>}
      {t.my_answer_needed && (
        <section className="card stack" aria-label="Your answer">
          <Next>{t.created_by_name} lists you here{me ? ` with a share of ${percent(t.owners.find((o) => o.user_id === meId)!.share_bps)}%` : ""}. Check the shares, the sources and the terms below. Then confirm, take your name off, or dispute it.</Next>
          <div className={s.actions}>
            <ConfirmButton label="Confirm" className="" danger={false} yesLabel="Confirm" disabled={busy} question="Confirm that this page is right as it stands now?" onConfirm={() => act(() => titles.cosign(t.id), "Confirmed")} />
            <ConfirmButton label="Take my name off" className="" yesLabel="Take it off" question="Take your name off? Your share stays on the page without a name." onConfirm={async () => { if (await run(() => titles.leave(t.id), "Your name is off the page")) router.push("/ip-registry"); }} /></div>
        </section>)}
      {open.map((c) => <ChangeCard key={c.id} c={c} meId={meId} onDone={refresh} />)}
      <section className="card stack" aria-label="About this title">
        <TitleState t={t} />
        {t.awaiting_count > 0 && t.is_party && !t.my_answer_needed && <Next>Waiting for {t.awaiting_cosign.map((u) => t.people[u] ?? "someone").join(", ")} to confirm.</Next>}
        {t.status === "disputed" && <Next>Someone on this page does not agree with it. {t.i_object ? "You can withdraw your objection when it is settled." : "Until it is settled, shares cannot change."}</Next>}
        <dl className="kv">
          <div><dt>Kind</dt><dd>{ITEM_LABEL[t.item_kind]}</dd></div>
          <div><dt>Made by</dt><dd>{t.is_creator ? "You" : t.created_by_name}, <SealedAt at={t.created_at} /></dd></div>
          {t.is_party && <div><dt>Who can see it</dt><dd>{VISIBILITY_LABEL[t.visibility]}{t.patent_safe ? ". Patent-safe mode is on" : ""}</dd></div>}
          {t.ownership_basis && <div><dt>Reason given</dt><dd className={s.text}>{t.ownership_basis}</dd></div>}
        </dl>
        {t.is_owner && <SwitchRow label="Patent-safe mode" hint="Ask again every time before this becomes public." checked={t.patent_safe} disabled={busy} onChange={(e) => void act(() => titles.edit(t.id, { patent_safe: e.target.checked }), "Saved")} />}
        <ErrorLine text={error} />
        <div className={s.actions}>
          {t.is_owner && <><button type="button" className="btn" onClick={() => setSheet("version")}>Add a new version</button><button type="button" className="btn" onClick={() => setSheet("see")}>Who can see it</button></>}
          <Link className="btn" href={`/ip-registry/titles/${encodeURIComponent(t.id)}/certificate`}>Page to print</Link>
          <Link className="btn" href={`/clean-title?item=${encodeURIComponent(t.id)}`}>Check the sources</Link>
        </div>
        <Technical rows={[["Fingerprint of the file (SHA-256)", t.sha256]]} />
      </section>
      <section className="card stack" aria-label="Claimed shares">
        <h2 className="flush">Claimed shares</h2>
        <div className={s.shares} aria-hidden="true">{t.owners.map((o, i) => <span key={i} style={{ width: `${o.share_bps / 100}%` }} />)}</div>
        <ul className={s.people}>{t.owners.map((o, i) => <li key={i} className={s.person} style={{ flexWrap: "wrap" }}><span><strong>{percent(o.share_bps)}%</strong> {o.user_id === meId ? "You" : o.display_name || o.name}{o.basis && <span className="muted small"> · {o.basis}</span>}</span><PersonTag state={o.state} /></li>)}</ul>
        {t.contributor_ids.length > 0 && <p className="small flush">Also worked on it: {t.contributor_ids.map((u) => t.people[u] ?? "Former member").join(", ")}</p>}
        {t.is_owner && t.status !== "disputed" && <div className={s.actions}><button type="button" className="btn btn-sm" onClick={() => setSheet("shares")}>Change the shares</button><button type="button" className="btn btn-sm" onClick={() => setSheet("transfer")}>Give my share to someone</button></div>}
      </section>
      <section className="card stack" aria-label="Terms">
        <h2 className="flush">Terms</h2>
        {t.terms ? <><p className="flush"><strong>{t.terms.licence_name}</strong></p><p className="small flush">{t.terms.summary}{t.terms.properties.field_of_use ? ` Field: ${t.terms.properties.field_of_use}.` : ""}{t.terms.properties.expires_on ? ` Until ${formatDay(String(t.terms.properties.expires_on))}.` : ""}</p>
          {(t.terms.custom_text || t.terms.text) && <details className={s.tech}><summary>Read the terms</summary><p className={s.text}>{t.terms.custom_text || t.terms.text}</p></details>}
          {t.terms.official_url && <p className="small flush"><a href={t.terms.official_url} target="_blank" rel="noreferrer">Official text</a></p>}
          <p className="small muted flush">These terms stay with the item when a share changes hands.</p></> : <p className="muted flush">No terms yet, so nobody can tell what they may do with it.</p>}
        {t.is_owner && <div><button type="button" className="btn btn-sm" onClick={() => setSheet("terms")}>{t.terms ? "Change the terms" : "Attach terms"}</button></div>}
      </section>
      <Sources t={t} onAdd={() => setSheet("source")} onChange={refresh} />
      {t.versions.length > 1 && <section className="card stack" aria-label="Versions"><h2 className="flush">Versions</h2><VersionList versions={t.versions} /></section>}
      <TrailView id={t.id} title={t.title} stamp={`${t.version}-${t.status}-${t.terms?.id}-${t.derived_from.length}-${t.cosigned_by.length}`} canExport={t.is_party} titlesOn={settings.titles_enabled} />
      <section className="card stack" aria-label="Something wrong?">
        <h2 className="flush">Something wrong?</h2>
        {t.i_object ? <div><ConfirmButton label="Withdraw my objection" danger={false} question="Withdraw it? The page goes back to its earlier status." yesLabel="Withdraw" onConfirm={() => act(() => titles.withdrawDispute(t.id), "Objection withdrawn")} /></div>
          : t.is_party ? <><p className="small muted flush">A dispute shows on the page and stops changes to the shares until it is settled. Agora does not decide who is right.</p><div><AskButton label="Dispute this page" danger prompt="What is not right?" submitLabel="Dispute" required onSubmit={(x) => act(() => titles.dispute(t.id, x), "Dispute opened")} /></div></>
            : <><p className="small muted flush">Tell the people on this page what you think is wrong. They see your name and your words. The page itself does not change.</p><div><AskButton label="Object" prompt="What is not right?" submitLabel="Send" required onSubmit={(x) => act(() => titles.object(t.id, x), "Sent to the people on this page")} /></div></>}
        {canDelete && <div><ConfirmButton label="Delete this title" question="Delete it for good?" yesLabel="Delete" onConfirm={async () => { if (await run(() => titles.remove(t.id), "Deleted")) router.push("/ip-registry"); }} /></div>}
      </section>
      <div><ReportContent parts={[{ surface: "ipregistry:title", id: t.id, what: "this title", mine: t.is_owner }, { surface: "ipregistry:terms", id: t.terms?.id, what: "its terms", mine: t.is_owner }, ...t.derived_from.map((e) => ({ surface: "ipregistry:source", id: e.id, what: "a source it was built from", mine: t.is_owner }))]} /></div>
      <p className="small muted">{t.statement}</p>
      <BottomSheet open={sheet !== null} onClose={() => setSheet(null)} width={600} title={{ terms: "Terms", shares: "Change the shares", transfer: "Give my share to someone", see: "Who can see it", version: "Add a new version", source: "Add a source" }[sheet ?? "terms"]}>
        {sheet === "terms" && (licences.data ? <TermsSheet t={t} done={done} licences={licences.data} warning={settings.disclosure_warning} /> : <ErrorLine text={licences.error} />)}
        {sheet === "shares" && <SharesSheet t={t} done={done} />}
        {sheet === "transfer" && <TransferSheet t={t} done={done} meId={meId} />}
        {sheet === "source" && <SourceForm t={t} done={done} licences={licences.data ?? {}} />}
        {sheet === "version" && <NewVersion hint="Everyone listed is asked to confirm again, because they confirmed the earlier file." onAdd={async (sha, n) => { await titles.addVersion(t.id, sha, n); done("Version added. Everyone is asked to confirm again"); }} />}
        {sheet === "see" && <VisibilityEditor now={{ visibility: t.visibility, group_id: t.group_id ?? "", understood: false }} warning={settings.disclosure_warning} fixedGroup={t.group_id}
          onSave={async (v) => { const out = await titles.edit(t.id, { visibility: v.visibility, ...(v.visibility === "public" ? { acknowledge_disclosure: t.visibility === "public" || v.understood } : {}) }); done(out.change?.status === "open" ? "Sent to the other owners. It stays as it is until they agree" : "Saved"); }} />}
      </BottomSheet>
    </div>
  );
}
