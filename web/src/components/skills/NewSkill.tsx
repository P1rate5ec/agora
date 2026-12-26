"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { signedSkills } from "@/lib/api/signedskills";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState, PageHeader } from "@/components/ui";
import { SkillForm } from "./SkillForm";
import { skillHref } from "./shared";

/** /signed-skills/new: a first version, `?from=` the next version of a skill of mine, `?edit=` an unpublished draft. */
export function NewSkill() {
  const router = useRouter();
  const q = useSearchParams();
  const edit = q?.get("edit") ?? "", from = q?.get("from") ?? "";
  const base = edit || from;
  const state = useApi(async () => {
    const [me, v] = await Promise.all([signedSkills.myKey(), base ? signedSkills.get(base) : Promise.resolve(null)]);
    return { me, v };
  }, [base]);
  const title = edit ? "Edit the draft" : from ? "New version" : "Write a skill";
  return (
    <>
      <PageHeader title={title} subtitle="Teach AI assistants something you do well." back={{ href: base ? skillHref(base) : "/signed-skills?tab=mine", label: "Back" }} />
      <Async state={state} skeletonCount={2}>
        {({ me, v }) => {
          if (!me.expert.verified) return <EmptyState k="verify" title="For verified experts" text="To write a skill, show work in your field: connect ORCID and import your publications." actions={[{ label: "Open my profile", href: "/profile" }, { label: "Browse skills", href: "/signed-skills" }]} />;
          if (v && (!v.mine || !v.content || (edit && v.status !== "draft"))) return <EmptyState k="skill" title="This version cannot be changed" text="Published text is fixed. Its author can make a new version." actions={[{ label: "Back to the skill", href: skillHref(v.version_id) }]} />;
          const version = !v ? 1 : edit ? v.version : Math.max(...v.versions.map((x) => x.version)) + 1;
          return (
            <SkillForm start={v?.content} version={version} submitLabel="Save draft" onCancel={() => router.push(v ? skillHref(v.version_id) : "/signed-skills?tab=mine")}
              onSubmit={async (d) => {
                const saved = edit ? await signedSkills.edit(edit, d) : await signedSkills.create(d, v?.skill_id);
                router.push(skillHref(saved.version_id));
              }} />
          );
        }}
      </Async>
    </>
  );
}
