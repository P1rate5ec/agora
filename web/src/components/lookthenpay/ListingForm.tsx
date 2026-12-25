"use client";
import { useRouter } from "next/navigation";
import { useState, type ChangeEvent, type FormEvent } from "react";
import { Skeleton, ErrorState, Select } from "@/components/kit";
import { Glyph } from "@/components/Glyph";
import { fingerprintFile } from "@/lib/evidence/fingerprint";
import { lookThenPay, type Claim, type ClaimCatalogue, type Listing } from "@/lib/api/lookthenpay";
import { formatNumber } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { amountText, fileSize, money, MoneyField, parseMoney, Problem, useAction } from "@/components/deals/parts";
import { ClaimBuilder } from "./ClaimBuilder";
import { FORMAT_WORDS } from "./claims";
import { keeps, lookAt, MAX_LOOK, readFile, type Look } from "./fileCheck";
import { KIND_WORDS } from "./words";

const MAX_FILE = 200 * 1024 * 1024;

export function looksLike(look: Look | null): string {
  if (!look?.format) return "This device cannot read what is inside. The claims are tested only when a buyer pays.";
  const name = FORMAT_WORDS[look.format] ?? look.format;
  return look.rows !== undefined && look.columns ? `${name}, ${formatNumber(look.rows)} rows, ${look.columns.length} columns` : name;
}

function Form({ cat, was }: { cat: ClaimCatalogue; was?: Listing }) {
  const router = useRouter();
  const d = was?.descriptor ?? {};
  const [file, setFile] = useState<{ name: string; size: number; sha: string; look: Look | null } | null>(null);
  const [reading, setReading] = useState(false);
  const [title, setTitle] = useState(was?.title ?? "");
  const [description, setDescription] = useState(d.description ?? "");
  const [kind, setKind] = useState(d.kind ?? "dataset");
  const [licence, setLicence] = useState(d.licence ?? "");
  const [claims, setClaims] = useState<Claim[]>(was?.assertions.map(({ id, kind: k, params }) => ({ id, kind: k, params })) ?? []);
  const [price, setPrice] = useState(amountText(was?.price_minor));
  const [currency, setCurrency] = useState(was?.currency ?? cat.currencies[0] ?? "USD");
  const [rights, setRights] = useState(!!was);
  const a = useAction();

  async function choose(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    if (!f) return;
    a.setError(null);
    if (f.size === 0) { a.setError("This file is empty."); return; }
    if (f.size > MAX_FILE) { a.setError(`This file is ${fileSize(f.size)}. The largest file you can sell is ${fileSize(MAX_FILE)}.`); return; }
    setReading(true);
    try {
      const sha = await fingerprintFile(f);
      setFile({ name: f.name.slice(-200), size: f.size, sha, look: f.size <= MAX_LOOK ? lookAt(await readFile(f)) : null });
    } catch {
      a.setError("This file could not be read on this device. Choose it again.");
    } finally {
      setReading(false);
    }
  }

  const minor = parseMoney(price);
  const tooHigh = minor !== null && minor > cat.max_price_minor;
  const sha = file?.sha ?? was?.artifact_sha256 ?? "";
  const missing = !sha ? "Choose the file first." : !title.trim() ? "Give the listing a title." : !claims.length ? "Add at least one claim a buyer can check."
    : !minor ? "Set a price, for example 25.00." : tooHigh ? `The highest price is ${money(cat.max_price_minor, currency)}.` : !rights ? "Confirm that you may sell this file." : null;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (missing) { a.setError(missing); return; }
    if (file?.look && claims.some((c) => keeps(c, file.look!, sha) === false)) { a.setError("Your file does not keep all of these claims. Remove or change the ones marked “Your file fails”."); return; }
    const body = {
      title: title.trim(), artifact_sha256: sha, assertions: claims, price_minor: minor!, currency,
      descriptor: { description: description.trim(), kind, licence: licence.trim(),
        ...(file ? { file_name: file.name, file_size: file.size, format: file.look?.format ?? undefined } : { file_name: d.file_name, file_size: d.file_size, format: d.format }) },
    };
    await a.run(async () => {
      const l = was ? await lookThenPay.edit(was.id, body) : await lookThenPay.create(body);
      router.replace(`/look-then-pay/${encodeURIComponent(l.id)}`);
    });
  }

  return (
    <form className="deal-form stack" onSubmit={(e) => void submit(e)} aria-label={was ? "Edit listing" : "New listing"} noValidate>
      {was && <p className="notice" role="note">Changes count for new buyers. Sales already started keep the claims, the price and the file they began with.</p>}
      <section className="card stack">
        <h2>1. The file</h2>
        <div className="deal-file">
          <div className="field"><label htmlFor="ltp-file">{was ? "Choose the file again to test your claims, or choose a new one" : "Choose the file you sell"}</label>
            <input id="ltp-file" type="file" onChange={(e) => void choose(e)} disabled={reading} aria-describedby="ltp-file-h" />
            <span id="ltp-file-h" className="hint">It is read on this device and stays here. Agora gets its fingerprint and size only. You send the file, encrypted, when somebody wants to buy it, so keep this exact copy.</span></div>
          <div role="status" className="small">
            {reading ? "Reading the file…" : file ? <><Glyph k="done" size="sm" /> <strong>{file.name}</strong> · {fileSize(file.size)} · {file.size > MAX_LOOK ? "too large to look inside on this device" : looksLike(file.look)}
              {was && file.sha !== was.artifact_sha256 ? " · this is a different file than before" : ""}</>
              : was ? <>Now listed: {d.file_name ?? "your file"}{d.file_size ? ` · ${fileSize(d.file_size)}` : ""}</> : null}
          </div>
        </div>
      </section>
      <section className="card stack">
        <h2>2. Describe it</h2>
        <div className="field"><label htmlFor="ltp-title">Title</label><input id="ltp-title" maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} /></div>
        <div className="field"><label htmlFor="ltp-desc">What is in it, how it was made, what it is good for</label>
          <textarea id="ltp-desc" rows={5} maxLength={4000} value={description} onChange={(e) => setDescription(e.target.value)} /></div>
        <div className="field"><label htmlFor="ltp-kind">Kind</label><Select id="ltp-kind" value={kind} onChange={setKind} options={cat.kinds.map((k) => ({ value: k, label: KIND_WORDS[k] ?? k }))} /></div>
        <div className="field"><label htmlFor="ltp-lic">What a buyer may do with it</label>
          <textarea id="ltp-lic" rows={2} maxLength={2000} value={licence} onChange={(e) => setLicence(e.target.value)} placeholder="For example: use it in your own research and publications, do not pass it on." /></div>
      </section>
      <section className="card stack">
        <h2>3. What you promise</h2>
        <p className="small muted" style={{ margin: 0 }}>A machine checks each of these after the buyer has paid. You are paid only if all of them pass, so promise what you know is true.</p>
        <ClaimBuilder cat={cat} claims={claims} onChange={(c) => { a.setError(null); setClaims(c); }} look={file?.look ?? null} sha256={sha} />
      </section>
      <section className="card stack">
        <h2>4. The price</h2>
        <MoneyField id="ltp-price" label="Price" value={price} onChange={setPrice} currency={currency} onCurrency={setCurrency} currencies={cat.currencies}
          invalid={price && minor === null ? "Write an amount such as 250 or 250.00." : tooHigh ? `The highest price is ${money(cat.max_price_minor, currency)}.` : null}
          hint="The buyer pays by card. The payment partner may keep a fee; the Deal Card shows it before you are paid." />
        <label className="check"><input type="checkbox" checked={rights} onChange={(e) => setRights(e.target.checked)} /> <span>I have the right to sell this file, and it holds no personal data I may not share.</span></label>
      </section>
      <Problem error={a.error} />
      <div className="row">
        <button className="btn btn-primary" type="submit" disabled={a.busy || reading}>{a.busy ? "Saving…" : was ? "Save changes" : "Put it on the market"}</button>
        <button className="btn btn-ghost" type="button" onClick={() => router.back()}>Cancel</button>
      </div>
      {!was && <p className="small muted">{cat.notice}</p>}
    </form>
  );
}

export function ListingForm({ id }: { id?: string }) {
  const state = useApi(async () => {
    const [cat, was] = await Promise.all([lookThenPay.claims(), id ? lookThenPay.listing(id) : undefined]);
    if (was && !was.mine) throw new Error("Only the seller can change this listing.");
    return { cat, was };
  }, [id]);
  if (state.error) return <ErrorState message={state.error} onRetry={state.reload} />;
  if (!state.data) return <Skeleton variant="field" count={4} label="Loading the form" />;
  return <Form cat={state.data.cat} was={state.data.was} />;
}
