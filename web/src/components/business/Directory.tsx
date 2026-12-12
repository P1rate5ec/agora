"use client";
import { Select } from "@/components/kit/Select";
import Link from "next/link";
import { useState } from "react";
import { Async } from "@/components/ui";
import { business, CATEGORY_LABEL, STAGE_LABEL, type Category } from "@/lib/api/business";
import { useApi } from "@/lib/useApi";
import s from "./business.module.css";

export function Directory() {
  const [kind, setKind] = useState("");
  const [field, setField] = useState("");
  const [lookingFor, setLookingFor] = useState("");
  const st = useApi(() => business.directory({ kind: kind || undefined, field: field || undefined, looking_for: lookingFor || undefined }), [kind, field, lookingFor]);
  return (
    <>
      <div className={s.filters}>
        <div className="field"><label htmlFor="biz-kind">Type</label>
          <Select id="biz-kind" value={kind} onChange={(v) => setKind(v)} options={[{ value: "", label: "All" }, { value: "startup", label: "Startups" }, { value: "business", label: "Businesses" }]} /></div>
        <div className="field"><label htmlFor="biz-field">Field</label>
          <input id="biz-field" type="search" value={field} onChange={(e) => setField(e.target.value)} placeholder="e.g. Ecology" /></div>
        <div className="field"><label htmlFor="biz-looking">Looking for</label>
          <Select id="biz-looking" value={lookingFor} onChange={(v) => setLookingFor(v)} options={[{ value: "", label: "Anything" }, ...(Object.keys(CATEGORY_LABEL) as Category[]).map((c) => ({ value: String(c), label: CATEGORY_LABEL[c] }))]} /></div>
      </div>
      <Async state={st} empty={(d) => d.length === 0}>
        {(orgs) => (
          <div className={s.cards}>
            {orgs.map((o) => (
              <Link key={o.slug} href={`/business/${o.slug}`} className={s.card}>
                <div className={s.cardHead}>
                  <span className={s.cardName}>{o.name}</span>
                  {o.verified && <span className={s.verified}>✓ verified</span>}
                </div>
                <span className={s.meta}>{o.kind === "startup" ? "Startup" : "Business"} · {STAGE_LABEL[o.stage] ?? o.stage}{o.location ? ` · ${o.location}` : ""}</span>
                {o.tagline && <span className="small">{o.tagline}</span>}
                <span className={s.meta}>{o.fields.join(" · ")}</span>
                {o.looking_for.length > 0 && <span className="small">Looking for: {o.looking_for.map((c) => CATEGORY_LABEL[c]).join(", ")}</span>}
                <span className={s.meta}>{o.open_briefs} open brief{o.open_briefs === 1 ? "" : "s"}</span>
              </Link>
            ))}
          </div>
        )}
      </Async>
    </>
  );
}
