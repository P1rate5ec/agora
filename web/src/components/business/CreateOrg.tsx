"use client";
import { Select } from "@/components/kit/Select";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { business, type OrgKind } from "@/lib/api/business";
import { orgBody, OrgFields, useOrgDraft } from "./OrgFields";
import { ActionNote, useAction } from "./useAction";

export function CreateOrg() {
  const router = useRouter();
  const [kind, setKind] = useState<OrgKind>("startup");
  const { d, set } = useOrgDraft();
  const act = useAction();
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    void act.run(async () => {
      const org = await business.createOrg({ ...orgBody(d), kind });
      router.push(`/business/${org.slug}`);
    });
  };
  return (
    <form className="stack" onSubmit={submit} aria-label="Create an organisation page">
      <div className="field"><label htmlFor="org-kind">Type</label>
        <Select id="org-kind" value={kind} onChange={(v) => setKind(v as OrgKind)} options={[{ value: "startup", label: "Startup (free listing)" }, { value: "business", label: "Business (paid)" }]} /></div>
      <OrgFields d={d} set={set} />
      <ActionNote error={act.error} note={null} />
      <p className="small muted">
        {kind === "business" ? "Your page is listed at once. Briefs and intro requests start when Agora sets up your plan; nothing is charged now. " : ""}
        You stay the owner and can invite teammates. Your organisation will never see a list of members.
      </p>
      <div><button className="btn btn-primary" type="submit" disabled={act.busy}>{act.busy ? "Creating…" : "Create page"}</button></div>
    </form>
  );
}
