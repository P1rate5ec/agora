"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { anomaly, type AnomalyEntry } from "@/lib/api/anomaly";
import { groups } from "@/lib/api";
import { invalidate } from "@/lib/queryCache";
import { useQuery } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";
import { ErrorState, toast } from "@/components/kit";
import { download } from "./draft";
import { EntryForm } from "./EntryForm";

/** The page around the form: a new entry, or an existing one with `id`. */
export function Editor({ id }: { id?: string }) {
  const router = useRouter();
  const options = useQuery(["anomaly", "options"], () => anomaly.options());
  const mine = useQuery(["groups", "mine"], () => groups.mine());
  const entry = useQuery(["anomaly", "entry", id ?? "-"], () => (id ? anomaly.entry(id) : Promise.resolve(null)));
  const [copy, setCopy] = useState<{ entry: AnomalyEntry; text: string } | null>(null);
  const back = id ? `/anomaly-drawer/${encodeURIComponent(id)}` : "/anomaly-drawer";

  function saved(e: AnomalyEntry, text?: string) {
    invalidate(["anomaly"]);
    if (text) {
      setCopy({ entry: e, text });
      window.scrollTo?.(0, 0);
      return;
    }
    toast({ message: id ? "Changes saved." : "It is in your drawer.", tone: "success" });
    router.push(`/anomaly-drawer/${encodeURIComponent(e.id)}`);
  }

  if (copy) return <SaveCopy entry={copy.entry} text={copy.text} onDone={() => router.push(`/anomaly-drawer/${encodeURIComponent(copy.entry.id)}`)} />;
  return (
    <>
      <PageHeader title={id ? "Change this result" : "Log a result"} topBarTitle={id ? "Change" : "Log a result"} back={{ href: back, label: id ? "Result" : "Anomaly Drawer" }}
        subtitle={id ? undefined : "Something you measured or saw that should not have happened. Only you can see it unless you share it with a group."} showSubtitleOnPhone />
      <Async state={options} skeleton="field" skeletonCount={4}>
        {(o) => (
          <Async state={entry} empty={() => false} skeleton="field" skeletonCount={4}>
            {(e) => (e && !e.mine
              ? <ErrorState message="Only the person who logged this can change it." />
              : <EntryForm key={e?.id ?? "new"} editing={e ?? undefined} options={o} groups={(mine.data ?? []).map((g) => ({ id: g.id, name: g.name }))}
                onSaved={saved} onCancel={() => router.push(back)} />)}
          </Async>
        )}
      </Async>
    </>
  );
}

function SaveCopy({ entry, text, onDone }: { entry: AnomalyEntry; text: string; onDone: () => void }) {
  const [got, setGot] = useState(false);
  return (
    <>
      <PageHeader title="Now save your copy" topBarTitle="Save your copy" />
      <section className="card stack">
        <p role="status">Your entry is in the drawer. Agora does not have its text, so this file is the only readable copy. When you leave this page the text is gone.</p>
        <div className="row">
          <button type="button" className="btn btn-primary" onClick={() => { download(`anomaly-${entry.id.slice(0, 8)}.json`, text); setGot(true); }}>{got ? "Save it again" : "Save my copy"}</button>
          <button type="button" className={`btn${got ? "" : " btn-ghost"}`} onClick={onDone}>{got ? "Done" : "Leave without a copy"}</button>
        </div>
      </section>
    </>
  );
}
