"use client";
import Link from "next/link";
import type { ReactNode } from "react";
import type { Profile } from "@/lib/api/profile";
import type { Work } from "@/lib/api/integrations";
import type { GlyphName } from "@/lib/glyphs";
import { isMessageKey, useT } from "@/lib/i18n";
import { Avatar, EmptyState, SectionHeading, Skeleton, SkeletonGroup, SkeletonShape } from "./kit";
import { ProfilePosts } from "./profile/ProfilePosts";
import { RankFlair } from "./rank/RankFlair";
import "@/styles/profile.css";

/** Editor sections a "fill this in" prompt can open (ProfileEditor focuses the matching field). */
export type EditSection = "basics" | "research" | "intent" | "questions" | "availability";

function Chips({ items, label }: { items: string[]; label: string }) {
  return <ul className="chips chips-static" aria-label={label}>{items.map((t) => <li key={t} className="chip">{t}</li>)}</ul>;
}

/** Link labels people know by their own spelling (N21). */
const LINK_LABELS: Record<string, string> = {
  orcid: "ORCID", github: "GitHub", gitlab: "GitLab", scholar: "Google Scholar", google_scholar: "Google Scholar",
  website: "Website", homepage: "Website", linkedin: "LinkedIn", researchgate: "ResearchGate", osf: "OSF", mastodon: "Fediverse",
  bluesky: "Bluesky", twitter: "X", x: "X", blog: "Blog", lab: "Lab",
};
export function linkLabel(k: string): string {
  return LINK_LABELS[k.toLowerCase()] ?? (k.charAt(0).toUpperCase() + k.slice(1));
}
const cap = (v: string) => v.charAt(0).toUpperCase() + v.slice(1);

/** One profile section. Someone else's empty section is simply absent; your own shows a prompt into the editor. */
function Part({ id, title, glyph, filled, own, prompt, onEdit, edit, children }: {
  id: string; title: string; glyph: GlyphName; filled: boolean; own: boolean; prompt: string; edit: EditSection;
  onEdit?: (s: EditSection) => void; children: ReactNode;
}) {
  if (!filled && !own) return null;
  return (
    <section className="card pv-part" aria-labelledby={`pv-${id}`}>
      <SectionHeading id={`pv-${id}`} glyph={glyph}>{title}</SectionHeading>
      {filled ? children : (
        <EmptyState compact glyph={glyph} text={prompt} actions={onEdit ? [{ label: `Add ${title.toLowerCase()}`, onClick: () => onEdit(edit) }] : []} />
      )}
    </section>
  );
}

/** A profile: cover, avatar, name, rank, career, bio, fields and the viewer's actions; then the sections that have
 * something in them (your own empty ones prompt you into the editor), papers and posts. `posts` adds the member's posts
 * (GET /feed/users/{id}/posts). */
export function ProfileView({ p, works, posts = false, actions, own = false, onEdit }: {
  p: Profile; works?: Work[]; posts?: boolean; actions?: ReactNode; own?: boolean; onEdit?: (s: EditSection) => void;
}) {
  const t = useT();
  const career = p.career_stage ? (isMessageKey(`ob.career.${p.career_stage}`) ? t(`ob.career.${p.career_stage}` as never) : p.career_stage) : "";
  const links = Object.entries(p.links ?? {});
  const goal = (g: string) => cap(isMessageKey(`ob.goal.${g}`) ? t(`ob.goal.${g}` as never) : g);
  const about = p.goals.length > 0 || !!p.availability || links.length > 0 || p.languages.length > 0;
  return (
    <div className="pv">
      <section className="pv-head" aria-labelledby="pv-name">
        <div className="pv-cover" aria-hidden="true" />
        <div className="pv-id">
          {own ? (
            <Link href="/profile/avatar" className="pv-avatar-link" aria-label="Change your avatar">
              <Avatar name={p.display_name} userId={p.user_id} size="xl" ring />
            </Link>
          ) : <Avatar name={p.display_name} userId={p.user_id} size="xl" />}
          <div className="pv-names">
            <h1 id="pv-name">{p.display_name}</h1>
            <RankFlair userId={p.user_id} />
            {career && <p className="pv-meta"><span>{career}</span></p>}
          </div>
        </div>
        {p.bio ? <p className="pv-bio">{p.bio}</p>
          : own && onEdit ? <button type="button" className="pv-add-bio" onClick={() => onEdit("basics")}>+ Add a short bio so people know what you work on</button> : null}
        {p.fields.length > 0 && <Chips items={p.fields} label="Fields" />}
        {actions && <div className="pv-actions">{actions}</div>}
      </section>

      <Part id="methods" title="Methods" glyph="skill" filled={p.methods.length > 0} own={own} onEdit={onEdit} edit="research"
        prompt="Add the methods and tools you use, so people with the same skills can find you.">
        <Chips items={p.methods} label="Methods" />
      </Part>
      <Part id="topics" title="Topics" glyph="study" filled={p.topics.length > 0} own={own} onEdit={onEdit} edit="research"
        prompt="Add the topics you work on: matching uses them to suggest people across fields.">
        <Chips items={p.topics} label="Topics" />
      </Part>
      <Part id="questions" title="Open questions" glyph="question" filled={p.open_questions.length > 0} own={own} onEdit={onEdit}
        edit="questions" prompt="What are you stuck on? Open questions help the right person reach out.">
        <ul className="pv-questions">{p.open_questions.map((q) => <li key={q}>{q}</li>)}</ul>
      </Part>
      <Part id="about" title="Looking for" glyph="seek" filled={about} own={own} onEdit={onEdit} edit="intent"
        prompt="Say what you are looking for (a collaborator, a mentor, a study group) and when you are free.">
        <dl className="pv-dl">
          {p.goals.length > 0 && <div><dt>Goals</dt><dd><Chips items={p.goals.map(goal)} label="Goals" /></dd></div>}
          {p.availability && <div><dt>Availability</dt><dd>{p.availability}</dd></div>}
          {p.languages.length > 0 && <div><dt>Languages</dt><dd>{p.languages.join(", ")}</dd></div>}
          {links.length > 0 && (
            <div><dt>Links</dt><dd className="pv-links">{links.map(([k, url]) => <a key={k} href={url} target="_blank" rel="noreferrer nofollow">{linkLabel(k)}</a>)}</dd></div>
          )}
        </dl>
      </Part>

      {(own || works === undefined || works.length > 0) && (
        <section className="card pv-part" aria-labelledby="pv-papers">
          <SectionHeading id="pv-papers" glyph="publish">Papers</SectionHeading>
          {works === undefined ? <Skeleton variant="line" count={2} /> : works.length > 0 ? (
            <ul className="pv-works">
              {works.map((w) => (
                <li key={w.doi ?? w.title}>
                  {w.doi ? <a href={`https://doi.org/${w.doi}`} target="_blank" rel="noreferrer">{w.title}</a> : <span>{w.title}</span>}
                  <span className="pv-work-meta">
                    {w.year && <span className="muted">{w.year}</span>}
                    {w.unverified ? <span className="tag">{t("oi.unverified")}</span>
                      : w.verified ? <span className="tag tag-accent">{t("oi.verifiedTag")}</span> : null}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            // M12: the import lives in Settings > Papers; the empty state leads there.
            <EmptyState compact glyph="publish" text="Add your papers so people who work on the same things can find you."
              actions={[{ label: "Import from ORCID or OpenAlex", href: "/settings/papers" }]} />
          )}
        </section>
      )}
      {posts && <ProfilePosts userId={p.user_id} own={own} name={p.display_name} />}
    </div>
  );
}

/** Loading placeholder shaped like the profile header and two sections. */
export function ProfileSkeleton() {
  return (
    <div className="pv" aria-busy="true">
      <SkeletonGroup label="Loading profile" className="pv-head">
          <div className="pv-cover" aria-hidden="true" />
          <div className="pv-id">
            <SkeletonShape variant="avatar" width={88} height={88} />
            <div className="pv-names pv-names-sk">
              <SkeletonShape variant="line" width={200} height={28} />
              <SkeletonShape variant="line" width={140} />
            </div>
          </div>
          <SkeletonShape variant="line" width="90%" />
          <SkeletonShape variant="line" width="70%" />
          <SkeletonShape variant="block" height={44} />
      </SkeletonGroup>
      <Skeleton variant="card" count={2} />
    </div>
  );
}
