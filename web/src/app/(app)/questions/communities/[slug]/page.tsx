"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { communityLabel, questions, type CommunityFull } from "@/lib/api/questions";
import { invalidate } from "@/lib/queryCache";
import { useApi } from "@/lib/useApi";
import { PageHeader, timeAgo } from "@/components/ui";
import { errText } from "@/components/questions/parts";
import { ConfirmButton } from "@/components/Confirm";
import { EmptyState, ErrorState, Skeleton, toast } from "@/components/kit";

/** /questions/communities/{slug}: the admins' page (description, rules, admins, bans). Others are sent to the list. */
export default function ManageCommunityPage() {
  const { slug } = useParams<{ slug: string }>();
  const c = useApi(() => questions.community(slug), [slug]);
  if (c.error) return <ErrorState message="This community is not available." onRetry={c.reload} />;
  if (!c.data) return <Skeleton variant="field" count={4} label="Loading community" />;
  if (!c.data.role) {
    return <EmptyState glyph="right" title="Admins only" text="Only this community's admins can manage it."
      actions={[{ label: `Open ${communityLabel(slug)}`, href: `/questions?c=${encodeURIComponent(slug)}` }]} />;
  }
  return <Manage key={c.data.slug} initial={c.data} />;
}

function Manage({ initial }: { initial: CommunityFull }) {
  const [c, setC] = useState(initial);
  const [name, setName] = useState(c.name);
  const [description, setDescription] = useState(c.description ?? "");
  const [rules, setRules] = useState(c.rules);
  const [adminRef, setAdminRef] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const bans = useApi(() => questions.bans(c.slug), [c.slug]);

  async function run(fn: () => Promise<CommunityFull | void>, done: string) {
    setErr(null);
    setMsg(null);
    try {
      const next = await fn();
      if (next) setC(next);
      invalidate(["questions"]);
      setMsg(done);
      toast({ message: done, tone: "success" });
    } catch (e) {
      setErr(errText(e, "That did not work. Try again."));
    }
  }
  const save = (e: FormEvent) => {
    e.preventDefault();
    run(() => questions.editCommunity(c.slug, { name: name.trim(), description: description.trim(), rules: rules.trim() }), "Saved.");
  };
  const addAdmin = (e: FormEvent) => {
    e.preventDefault();
    // Accepts a profile link (…/profile/<id>) or the id itself.
    const id = adminRef.trim().split("/profile/").pop()?.split(/[?#/]/)[0] ?? "";
    if (!id) return;
    run(async () => { const r = await questions.addAdmin(c.slug, id); setAdminRef(""); return r; }, "Admin added. They were notified.");
  };

  return (
    <div className="q-manage">
      <Link href={`/questions?c=${encodeURIComponent(c.slug)}`} className="q-back small">← {communityLabel(c.slug)}</Link>
      <PageHeader title={`Manage ${communityLabel(c.slug)}`} topBarTitle="Manage" showTitleOnPhone
        subtitle={`You are ${c.role === "owner" ? "the owner" : "an admin"}. ${c.members ?? 0} members.`} />
      <p className="q-staff-note small"><span className="q-role">{c.role}</span> Community admin tools. Agora&apos;s own rules and staff decisions still apply.</p>
      {msg && <p role="status" className="small muted">{msg}</p>}
      {err && <p role="alert" className="alert alert-error small">{err}</p>}
      <form className="q-panel-card stack" onSubmit={save} aria-label="Community details">
        <label className="field">Name<input value={name} maxLength={80} onChange={(e) => setName(e.target.value)} /></label>
        <label className="field">What it is for<textarea rows={3} maxLength={500} value={description} onChange={(e) => setDescription(e.target.value)} /></label>
        <label className="field">Rules<textarea rows={6} maxLength={5000} value={rules} onChange={(e) => setRules(e.target.value)} /></label>
        <div className="row"><button type="submit" className="btn btn-sm btn-primary">Save</button></div>
      </form>
      <section className="q-panel-card stack" aria-label="Admins">
        <h2 className="section-h">Admins</h2>
        <ul className="plain">
          {(c.admins ?? []).map((a) => (
            <li key={a.user_id} className="spread q-rail-row">
              <span>{a.display_name || "Member"} <span className="tag small">{a.role}</span></span>
              {(c.role === "owner" || a.role !== "owner") && (
                <ConfirmButton label={a.role === "owner" ? "Step down" : "Remove"} className="btn-sm btn-ghost"
                  question={a.role === "owner" ? "Step down as owner? The longest-serving admin takes over." : `Remove ${a.display_name || "this member"} as admin?`}
                  yesLabel={a.role === "owner" ? "Step down" : "Remove"}
                  onConfirm={() => run(() => questions.removeAdmin(c.slug, a.user_id), "Updated.")} />
              )}
            </li>
          ))}
        </ul>
        <form className="row" onSubmit={addAdmin} aria-label="Add an admin">
          <input aria-label="Member's profile link" placeholder="Paste a member's profile link" value={adminRef} maxLength={200}
            onChange={(e) => setAdminRef(e.target.value)} />
          <button type="submit" className="btn btn-sm">Add admin</button>
        </form>
        <p className="small muted">Only members who joined {communityLabel(c.slug)} can become admins. Stepping down as owner hands the community to the longest-serving admin.</p>
      </section>
      <section className="q-panel-card stack" aria-label="Bans">
        <h2 className="section-h">Banned from posting</h2>
        {bans.data?.items.length ? (
          <ul className="plain">
            {bans.data.items.map((b) => (
              <li key={b.ban_id} className="spread q-rail-row">
                <span>{b.display_name}{b.reason && <span className="small muted"> · {b.reason}</span>} <span className="small muted">· {timeAgo(b.created_at)}</span></span>
                <button type="button" className="btn btn-ghost btn-sm"
                  onClick={() => run(async () => { await questions.unban(c.slug, b.ban_id); bans.reload(); }, "Ban lifted.")}>Lift ban</button>
              </li>
            ))}
          </ul>
        ) : <p className="small muted">Nobody is banned. Ban a writer from the menu on their post.</p>}
      </section>
    </div>
  );
}
