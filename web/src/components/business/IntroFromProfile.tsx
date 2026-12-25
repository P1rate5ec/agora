"use client";
import { useState } from "react";
import { Select } from "@/components/kit/Select";
import { business } from "@/lib/api/business";
import { useApi } from "@/lib/useApi";
import { IntroForm } from "./OrgHands";

const PAID = ["startup_plus", "business", "partner"];

/** On a member's profile: seat holders of a paid organisation can ask for an intro. Shows nothing to anyone else,
 * and says nothing about whether this member takes such requests. */
export function IntroFromProfile({ userId }: { userId: string }) {
  const me = useApi(() => business.me());
  const [open, setOpen] = useState(false);
  const [slug, setSlug] = useState<string | null>(null);
  const orgs = (me.data?.orgs ?? []).filter((o) => o.accepted && o.status === "active" && PAID.includes(o.plan));
  if (!orgs.length) return null;
  const org = orgs.find((o) => o.slug === slug) ?? orgs[0]!;
  return (
    <section className="card stack" aria-label="Business intro">
      {!open ? (
        <div><button type="button" className="btn btn-sm" onClick={() => setOpen(true)}>Send an intro request as {org.name}</button></div>
      ) : (
        <>
          {orgs.length > 1 && (
            <div className="field"><label htmlFor="intro-as">From</label>
              <Select id="intro-as" value={org.slug} onChange={setSlug} options={orgs.map((o) => ({ value: o.slug, label: o.name }))} /></div>
          )}
          <IntroForm slug={org.slug} target={{ user_id: userId }} label={`Intro request from ${org.name}`} />
        </>
      )}
    </section>
  );
}
