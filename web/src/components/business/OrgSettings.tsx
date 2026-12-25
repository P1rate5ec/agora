"use client";
import { useRouter } from "next/navigation";
import { business, type Org } from "@/lib/api/business";
import { ConfirmButton } from "@/components/Confirm";
import { orgBody, OrgFields, useOrgDraft } from "./OrgFields";
import { ActionNote, useAction } from "./useAction";

export function OrgSettings({ org, onChange }: { org: Org; onChange: () => void }) {
  const router = useRouter();
  const act = useAction();
  const { d, set } = useOrgDraft({
    name: org.name, tagline: org.tagline, about: org.about, website: org.website, location: org.location,
    fields: org.fields.join(", "), stage: org.stage, team_size: String(org.team_size), looking_for: org.looking_for,
  });
  return (
    <div className="stack">
      <details>
        <summary>Edit the page</summary>
        <form className="stack" aria-label="Edit organisation page" onSubmit={(e) => {
          e.preventDefault();
          void act.run(async () => { await business.updateOrg(org.slug, orgBody(d)); onChange(); }, "Saved.");
        }}>
          <OrgFields d={d} set={set} idPrefix="edit" />
          {org.verified && <p className="small muted">Changing the name or website removes the verified mark until Agora checks it again.</p>}
          <div><button className="btn btn-primary btn-sm" type="submit" disabled={act.busy}>Save page</button></div>
        </form>
      </details>
      {org.my_role === "owner" && org.status !== "suspended" && (
        <div>
          <ConfirmButton label="Close this organisation" yesLabel="Close for good"
            question="Delete the page, seats, briefs, raised hands and intro requests? This cannot be undone."
            onConfirm={async () => { await act.run(async () => { await business.deleteOrg(org.slug); router.push("/business"); }); }} />
        </div>
      )}
      <ActionNote error={act.error} note={act.note} />
    </div>
  );
}
