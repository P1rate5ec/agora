"use client";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { SwitchRow } from "@/components/kit/Controls";
import { Select } from "@/components/kit/Select";
import { Choices, ErrorLine, Field, FilePick, useAct, type HashedFile } from "@/components/evidence/parts";
import { PeoplePicker, type Person } from "@/components/evidence/PeoplePicker";
import s from "@/components/evidence/evidence.module.css";
import { ledger } from "@/lib/api/ledger";
import { ITEM_LABEL, ipregistry, titles, type IpSettings, type RecordKind, type TitleKind } from "@/lib/api/ipregistry";
import { download } from "@/lib/browserCrypto";
import { textSha256 } from "@/lib/evidence/proof";
import { useApi } from "@/lib/useApi";
import { ContributorFields, LicencePicker, ShareFields, VisibilityFields, seenProblem, shareProblem, toContributors, toOwners, type Named, type Seen, type ShareRow } from "./fields";

const TITLE_KINDS: TitleKind[] = ["dataset", "model", "code", "analysis"];

/** Logged work of the chosen group can be linked as evidence. Its lines stay visible to that group only. */
function WorkLink({ groupId, value, onChange }: { groupId: string; value: string; onChange: (v: string) => void }) {
  const list = useApi(() => (groupId ? ledger.subjects(groupId).catch(() => []) : Promise.resolve([])), [groupId]);
  if (!list.data?.length) return null;
  return <Field id="ip-work" label="Link logged work (optional)" hint="From the group's contribution ledger. Only people in the group see those lines."><Select id="ip-work" value={value} onChange={onChange} options={[{ value: "", label: "None" }, ...list.data.map((x) => ({ value: x.subject_id, label: x.label }))]} /></Field>;
}

export function NewItem({ settings, me }: { settings: IpSettings; me: { user_id: string; display_name: string } }) {
  const router = useRouter();
  const [type, setType] = useState<"record" | "title">("record");
  const [kind, setKind] = useState<RecordKind>("dataset");
  const [titleKind, setTitleKind] = useState<TitleKind>("dataset");
  const [file, setFile] = useState<HashedFile | null>(null);
  const [idea, setIdea] = useState("");
  const [name, setName] = useState("");
  const [about, setAbout] = useState("");
  const [licence, setLicence] = useState("CC-BY-4.0");
  const [custom, setCustom] = useState("");
  const [who, setWho] = useState<Named[]>([]);
  const [shares, setShares] = useState<ShareRow[]>([{ user_id: me.user_id, name: "You", percent: "100", basis: "" }]);
  const [helpers, setHelpers] = useState<Person[]>([]);
  const [safe, setSafe] = useState(false);
  const [seen, setSeen] = useState<Seen>({ visibility: "private", group_id: "", understood: false });
  const [work, setWork] = useState("");
  const { busy, error, setError, run } = useAct();
  const isTitle = type === "title", asText = !isTitle && kind === "idea" && !file;
  const catalogue = useApi(() => (settings.titles_enabled ? titles.licences().then((x) => x.licences) : Promise.resolve(null)), [settings.titles_enabled]);
  const options = Object.fromEntries(Object.entries(settings.licenses).map(([k, v]) => [k, catalogue.data?.[k] ?? v]));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const sha256 = file?.sha256 ?? (asText && idea.trim() ? textSha256(idea) : null);
    const bad = !name.trim() ? "Give it a name." : !sha256 ? (asText ? "Write down the idea, or choose a file that describes it." : "Choose the file.") : seenProblem(seen) ?? (isTitle ? shareProblem(shares) : licence === "custom" && !custom.trim() ? "Write your terms." : null);
    if (bad || !sha256) return setError(bad);
    const common = { title: name.trim(), sha256, visibility: seen.visibility, group_id: seen.group_id || null, patent_safe: safe, acknowledge_disclosure: seen.visibility === "public" ? seen.understood : undefined };
    void run(async () => {
      if (isTitle) {
        const t = await titles.create({ ...common, item_kind: titleKind, owners: toOwners(shares), contributor_ids: helpers.map((p) => p.user_id), ownership_basis: about, ledger_subject_id: work || undefined });
        router.push(`/ip-registry/titles/${encodeURIComponent(t.id)}`);
      } else {
        const r = await ipregistry.create({ ...common, kind, description: about, license: licence, license_text: licence === "custom" ? custom : null, contributors: toContributors(who), ...(work ? { ledger_subject_kind: "project", ledger_subject_id: work } : {}) });
        router.push(`/ip-registry/records/${encodeURIComponent(r.id)}`);
      }
    }, "Registered");
  };
  return (
    <form className="stack" onSubmit={submit} aria-label="Register something" noValidate>
      <section className="card stack">
        {settings.titles_enabled && <Choices legend="What do you need?" name="ip-type" value={type} onChange={setType} options={[
          { value: "record", label: "A record", hint: "Shows what you had and when, who worked on it, and what others may do with it." },
          { value: "title", label: "A title with shares", hint: "For something several people own together: shares everyone confirms, sources, terms that travel along, transfers." }]} />}
        <Field id="ip-kind" label="Kind">{isTitle ? <Select id="ip-kind" value={titleKind} onChange={(v) => setTitleKind(v as TitleKind)} options={TITLE_KINDS.map((k) => ({ value: k, label: ITEM_LABEL[k] }))} />
          : <Select id="ip-kind" value={kind} onChange={(v) => setKind(v as RecordKind)} options={settings.kinds.map((k) => ({ value: k, label: ITEM_LABEL[k] }))} />}</Field>
        <Field id="ip-name" label="Name"><input id="ip-name" type="text" maxLength={300} value={name} onChange={(e) => setName(e.target.value)} /></Field>
        {!isTitle && kind === "idea" && !file && <><Field id="ip-idea" label="The idea" hint="Stays in this browser; only a fingerprint is sent. Keep the exact text: without it nobody can compare."><textarea id="ip-idea" rows={5} value={idea} onChange={(e) => setIdea(e.target.value)} aria-describedby="ip-idea-hint" /></Field>
          {idea.trim() && <div><button type="button" className="btn btn-sm" onClick={() => download(new Blob([idea], { type: "text/plain" }), "idea.txt")}>Download the text</button></div>}</>}
        <FilePick label={asText ? "Or a file that describes it" : "File"} value={file} onChange={setFile} />
        <Field id="ip-about" label={isTitle ? "Why these people own it (optional)" : "Description (optional)"} hint={seen.visibility === "public" ? "Everyone can read this." : undefined}><textarea id="ip-about" rows={3} maxLength={isTitle ? 2000 : 20_000} value={about} onChange={(e) => setAbout(e.target.value)} /></Field>
      </section>
      <section className="card stack">
        {isTitle ? <><ShareFields value={shares} onChange={setShares} groupId={seen.group_id} /><PeoplePicker label="Worked on it, without a share (optional)" value={helpers} onChange={setHelpers} exclude={shares.flatMap((x) => (x.user_id ? [x.user_id] : []))} hint="They confirm the page too." /></>
          : <ContributorFields value={who} onChange={setWho} meId={me.user_id} />}
      </section>
      {!isTitle && <section className="card stack"><LicencePicker value={licence} onChange={setLicence} options={options} custom={custom} onCustom={setCustom} /></section>}
      <section className="card stack">
        <VisibilityFields value={seen} onChange={(v) => { setSeen(v); setWork(""); }} warning={settings.disclosure_warning} />
        <SwitchRow label="Patent-safe mode" hint="For something you may want to patent. Agora asks again every time before anything here becomes public." checked={safe} onChange={(e) => setSafe(e.target.checked)} />
        <WorkLink groupId={seen.group_id} value={work} onChange={setWork} />
      </section>
      <ErrorLine text={error} />
      <div className={s.actions}><button className="btn btn-primary" disabled={busy}>{busy ? "Registering…" : "Register"}</button></div>
      <p className="small muted">{settings.statement}</p>
    </form>
  );
}
