"use client";
import { useState, type FormEvent, type ReactNode } from "react";
import { ACCESS, SIZES, datafinder, labelOf, type Descriptor, type Hit, type SearchResult } from "@/lib/api/datafinder";
import { CardHead, errText } from "@/components/discovery/parts";
import { StatusTag } from "@/components/ui";
import { BottomSheet, EmptyState } from "@/components/kit";

/** What is said about a dataset; never whose it is. Null when its description was removed. */
export function Dataset({ d, status, as }: { d: Descriptor | null; status?: ReactNode; as?: "h2" | "h3" }) {
  if (!d) return <CardHead as={as} title="A dataset that is no longer listed" status={status} />;
  return (
    <div className="df-dataset">
      <CardHead as={as} title={`${d.modality}${d.organism ? ` · ${d.organism}` : ""}`} status={status} />
      <p className="small muted">{labelOf(SIZES, d.size_bucket)} dataset · {labelOf(ACCESS, d.access_terms)}</p>
      {!!d.conditions?.length && <p className="small">Details: {d.conditions.join(", ")}</p>}
    </div>
  );
}

export function Search() {
  const [text, setText] = useState("");
  const [modality, setModality] = useState("");
  const [organism, setOrganism] = useState("");
  const [result, setResult] = useState<SearchResult | null>(null);
  const [asked, setAsked] = useState<string[]>([]);
  const [asking, setAsking] = useState<Hit | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function search(e: FormEvent) {
    e.preventDefault();
    if (text.trim().length < 3) { setError("Describe what you need in a few words."); return; }
    setBusy(true);
    setError(null);
    try {
      setResult(await datafinder.search({ text: text.trim(), modality: modality.trim() || undefined, organism: organism.trim() || undefined }));
      setAsked([]);
    } catch (x) {
      setError(errText(x));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <form className="card stack" onSubmit={search} aria-label="Search for data" noValidate>
        <div className="field"><label htmlFor="df-q">What data do you need?</label>
          <textarea id="df-q" rows={3} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} /></div>
        <div className="mp-two">
        <div className="field"><label htmlFor="df-m">Kind of data (optional)</label>
          <input id="df-m" type="text" maxLength={100} value={modality} onChange={(e) => setModality(e.target.value)} /></div>
        <div className="field"><label htmlFor="df-o">Organism or material (optional)</label>
          <input id="df-o" type="text" maxLength={100} value={organism} onChange={(e) => setOrganism(e.target.value)} /></div>
        </div>
        {error && <p role="alert" className="alert alert-error">{error}</p>}
        <div className="row"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Searching…" : "Search"}</button></div>
        <p className="small muted">No group is named and no data is here, only short descriptions. Searches per day are limited.</p>
      </form>
      {result && (
        <section className="stack" aria-label="Results" aria-live="polite">
          {result.datasets.length === 0 ? <EmptyState compact glyph="search" title="Nothing found" text="Try broader words, or check back later." />
            : <p className="small muted">{result.count} dataset{result.count === 1 ? "" : "s"}</p>}
          <ul className="mp-list">
            {result.datasets.map((d) => (
              <li key={d.ref} className="card mp-card">
                <Dataset d={d} status={asked.includes(d.ref) ? <StatusTag status="pending" label="Request sent" /> : undefined} />
                {!asked.includes(d.ref) && (
                  <div className="mp-acts"><button type="button" className="btn btn-sm btn-primary" onClick={() => setAsking(d)}>Ask this group</button></div>
                )}
              </li>
            ))}
          </ul>
          {result.limited && <p className="notice">You have been shown as many different datasets as one week allows.</p>}
        </section>
      )}
      <BottomSheet open={!!asking} onClose={() => setAsking(null)} title="Ask the group">
        {asking && <Ask hit={asking} onDone={() => { setAsked((a) => [...a, asking.ref]); setAsking(null); }} />}
      </BottomSheet>
    </div>
  );
}

function Ask({ hit, onDone }: { hit: Hit; onDone: () => void }) {
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function send(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await datafinder.ask(hit.ref, message.trim());
      onDone();
    } catch (x) {
      setError(errText(x));
      setBusy(false);
    }
  }
  return (
    <form className="stack" onSubmit={send} aria-label="Request">
      <Dataset as="h3" d={hit} />
      <div className="field"><label htmlFor="df-msg">Your message</label>
        <textarea id="df-msg" rows={4} maxLength={2000} value={message} onChange={(e) => setMessage(e.target.value)} /></div>
      <p className="notice">They see your message and your research fields, not your name. If they agree, you both see who the other is and a private conversation opens.</p>
      {error && <p role="alert" className="alert alert-error">{error}</p>}
      <div className="row"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Sending…" : "Send request"}</button></div>
    </form>
  );
}
