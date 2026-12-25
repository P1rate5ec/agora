import Link from "next/link";
import type { Integrity } from "@/lib/api/publishing";

const pct = (x: number) => `${Math.round(x * 100)}%`;
const times = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** The automatic checks in plain words. They are hints for a person, not a verdict. */
export function CheckReport({ report: r, links = true }: { report: Integrity; links?: boolean }) {
  const ref = r.references;
  const problems = [
    ...ref.invalid_dois.map((d) => `Reference ${d.index + 1} has a DOI that looks mistyped: ${d.doi}`),
    ...ref.duplicates.map((d) => `Reference ${d.index + 1} repeats reference ${d.same_as + 1}`),
    ...(ref.flags.includes("high_self_citation") ? [`${pct(ref.self_citation_ratio)} of the references seem to be the authors' own work`] : []),
  ];
  return (
    <ul className="pub-rows" aria-label="Checks">
      <li><div className="pub-row-main"><strong>Same text elsewhere</strong>
        <p>{r.similarity.matches.length ? "Overlap with other manuscripts on Agora:" : `No overlap found with ${times(r.similarity.compared_with, "other manuscript", "other manuscripts")} on Agora.`}</p>
        {r.similarity.matches.length > 0 && <ul>{r.similarity.matches.map((x, i) => <li key={i}>about {pct(x.contained)} with {links && x.manuscript_id && x.same_group ? <Link href={`/publishing/${encodeURIComponent(x.manuscript_id)}`}>{x.title}</Link> : x.title}</li>)}</ul>}
        <p className="small muted">Compares with manuscripts on Agora only, not with the rest of the web.</p></div>
        <span className={`tag${r.similarity.status === "flagged" ? " tag-accent" : ""}`}>{r.similarity.status === "flagged" ? "Look at this" : "Fine"}</span></li>
      <li><div className="pub-row-main"><strong>Repeated figures</strong>
        {r.figures.duplicates.length ? <ul>{r.figures.duplicates.map((d, i) => <li key={i}>{d.figure} looks like {d.matches}</li>)}</ul> : <p>{r.figures.count ? `${times(r.figures.count, "figure", "figures")} checked, none repeated.` : "No figures added yet."}</p>}</div>
        <span className={`tag${r.figures.status === "flagged" ? " tag-accent" : ""}`}>{r.figures.status === "flagged" ? "Look at this" : r.figures.count ? "Fine" : "Not checked"}</span></li>
      <li><div className="pub-row-main"><strong>References</strong>
        {problems.length ? <ul>{problems.map((x) => <li key={x}>{x}</li>)}</ul> : <p>{ref.count ? `${times(ref.count, "reference", "references")} checked, ${ref.with_doi} with a DOI.` : "No references listed yet."}</p>}
        <p className="small muted">Checks how references are written, not whether they exist.</p></div>
        <span className={`tag${ref.status === "flagged" ? " tag-accent" : ""}`}>{ref.status === "flagged" ? "Look at this" : ref.count ? "Fine" : "Not checked"}</span></li>
      {r.external && <li><div className="pub-row-main"><strong>Outside services</strong><p>{[r.external.similarity, r.external.paper_mill].every((x) => x?.status === "not_configured") ? "No web-wide plagiarism or paper-mill check is connected. Look for yourself before you decide." : "Checked; see the notes with your editors."}</p></div><span className="tag">Not checked</span></li>}
    </ul>
  );
}
