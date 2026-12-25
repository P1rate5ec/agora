"use client";
import { useState } from "react";
import Link from "next/link";
import { Async } from "@/components/ui";
import { AskButton } from "@/components/Confirm";
import { business, CATEGORY_LABEL, STAGE_LABEL, type Org } from "@/lib/api/business";
import { useApi } from "@/lib/useApi";
import { BriefItem } from "./Briefs";
import { OrgBriefs } from "./OrgBriefs";
import { OrgHands, SentIntros } from "./OrgHands";
import { OrgPlan } from "./OrgPlan";
import { OrgSettings } from "./OrgSettings";
import { OrgTeam } from "./OrgTeam";
import { Section } from "./Section";
import { ActionNote, useAction } from "./useAction";
import s from "./business.module.css";
import { Glyph } from "@/components/Glyph";

function OwnerTools({ org, reload }: { org: Org; reload: () => void }) {
  const [version, setVersion] = useState(0);
  const usage = useApi(() => business.usage(org.slug), [org.slug, version]);
  const bump = () => setVersion((v) => v + 1);
  const role = org.my_role!;
  const active = org.status !== "suspended";
  return (
    <>
      {!active && <p className="alert alert-error" role="alert">Agora has suspended this organisation. Members cannot see it. Contact support to sort it out.</p>}
      {active && (
        <>
          <Section num="03" glyph="hand" title="Raised hands" id="hands" lede="Members who said they are interested. You see their pen name, badges and note. Accepting opens a direct chat.">
            <OrgHands slug={org.slug} paid={!!usage.data?.intros_quota} onSent={bump} />
          </Section>
          <Section num="04" glyph="bond" title="Intro requests" id="sent" lede="A repeat to the same person is counted but not delivered again. You are only told when someone accepts.">
            <SentIntros slug={org.slug} version={version} />
          </Section>
          <Section num="05" glyph="write" title="Your briefs" id="new-brief">
            <OrgBriefs slug={org.slug} role={role} onChange={() => { reload(); bump(); }} />
          </Section>
        </>
      )}
      <Section num="06" glyph="person" title="Team" id="team">
        <OrgTeam slug={org.slug} role={role} />
      </Section>
      <Section num="07" glyph="money" title="Plan and usage" id="usage">
        <OrgPlan slug={org.slug} kind={org.kind} role={role} version={version} />
      </Section>
      {role !== "member" && (
        <Section num="08" glyph="make" title="Page settings" id="settings">
          <OrgSettings org={org} onChange={reload} />
        </Section>
      )}
    </>
  );
}

function ReportOrg({ slug }: { slug: string }) {
  const act = useAction();
  return (
    <div>
      <AskButton label="Report this page" className="btn-sm btn-ghost" required prompt="What is wrong? (for example, it pretends to be someone else)" submitLabel="Send report"
        onSubmit={async (text) => { await act.run(async () => { await business.report(slug, "other", text); }, "Thank you. Agora staff will look."); }} />
      <ActionNote error={act.error} note={act.note} />
    </div>
  );
}

export function OrgDetail({ slug }: { slug: string }) {
  const st = useApi(() => business.org(slug), [slug]);
  return (
    <>
      <p><Link href="/business">← Business</Link></p>
      {st.error && !st.data && <h1>Organisation</h1>}
      <Async state={st}>
        {(org) => (
          <>
            <header className={s.hero}>
              <div>
                <p className={s.eyebrow}>{org.kind === "startup" ? "Startup" : "Business"} · {STAGE_LABEL[org.stage] ?? org.stage}{org.location ? ` · ${org.location}` : ""}</p>
                <h1 className={s.title}>{org.name}{org.verified && <span className={s.verified} title="Verified by Agora staff"> ✓ verified</span>}</h1>
                {org.tagline && <p className={s.lede}>{org.tagline}</p>}
              </div>
              <Glyph k={org.kind === "startup" ? "make" : "market"} className={s.mark} />
            </header>
            <Section num="01" glyph="read" title="About" id="about">
              {org.about && <p>{org.about}</p>}
              <p className={s.meta}>{org.fields.join(" · ")}{org.team_size ? ` · team of ${org.team_size}` : ""}{org.founded_year ? ` · since ${org.founded_year}` : ""}</p>
              {org.looking_for.length > 0 && <p className="small">Looking for: {org.looking_for.map((c) => CATEGORY_LABEL[c]).join(", ")}</p>}
              {/^https?:\/\//i.test(org.website) && <p className="small"><a href={org.website} rel="noopener noreferrer nofollow" target="_blank">{org.website}</a></p>}
              {!org.my_role && <ReportOrg slug={org.slug} />}
            </Section>
            <Section num="02" glyph="chance" title="Open briefs" id="org-briefs">
              {org.open_briefs.length === 0 ? <p className="muted small">No open briefs.</p> : org.open_briefs.map((b) => <BriefItem key={b.id} brief={b} showOrg={false} canRaise={!org.my_role} />)}
            </Section>
            {org.my_role && <OwnerTools org={org} reload={st.reload} />}
          </>
        )}
      </Async>
    </>
  );
}
