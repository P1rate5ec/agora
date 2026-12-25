"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { anomaly, type AnomalyEntry } from "@/lib/api/anomaly";
import { groups } from "@/lib/api";
import { invalidate } from "@/lib/queryCache";
import { useQuery } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { Async, PageHeader } from "@/components/ui";
import { toast } from "@/components/kit";
import { FACTS } from "./draft";
import "@/styles/anomaly.css";
import { COMPARING, day, directionLabel, entryTitle, errText, FACT_LABELS } from "./words";

export function EntryView({ id }: { id: string }) {
  const state = useQuery(["anomaly", "entry", id], () => anomaly.entry(id));
  const e = state.data;
  return (
    <>
      <PageHeader title={e ? entryTitle(e) : "Result"} topBarTitle="Result" showTitleOnPhone back={{ href: "/anomaly-drawer", label: "Anomaly Drawer" }}
        actions={e?.mine ? <Link href={`/anomaly-drawer/${encodeURIComponent(id)}/edit`} className="btn">Change</Link> : undefined} />
      <Async state={state}>{(x) => <Entry e={x} />}</Async>
    </>
  );
}

function Comparing({ e }: { e: AnomalyEntry }) {
  const text = {
    off: "This entry is only kept, not compared with other people's.",
    outdated: "The way we compare results has improved. Open this entry with Change and save it again to have it compared.",
    waiting: "Comparing starts a few days after an entry is written or rewritten.",
    on: "Compared with other people's results once a day. You will get a notification if someone fits.",
  }[e.comparing ?? "off"];
  return (
    <section className="card stack" aria-labelledby="an-cmp">
      <h2 id="an-cmp">{COMPARING[e.comparing ?? "off"]}</h2>
      <p className="small">{text}</p>
      {!!e.hints?.length && <ul className="small an-hints">{e.hints.map((h) => <li key={h}>{h}</li>)}</ul>}
    </section>
  );
}

function Entry({ e }: { e: AnomalyEntry }) {
  const router = useRouter();
  const mine = useQuery(["groups", "mine"], () => groups.mine());
  const [err, setErr] = useState<string | null>(null);
  const group = e.group_id ? mine.data?.find((g) => g.id === e.group_id)?.name ?? "one of your groups" : null;
  const shown = FACTS.filter((k) => e[k]);
  return (
    <div className="stack">
      {e.mode === "hash_only"
        ? <p className="notice">You kept the words of this entry on your own device. Agora has codes to compare, not the text. Your saved copy is the only readable one.</p>
        : (
          <dl className="kv">
            {shown.map((k) => <div key={k}><dt>{e.mine ? FACT_LABELS[k] : FACT_LABELS[k].replace(/\byou\b/g, "they")}</dt><dd className="an-text">{k === "direction" ? directionLabel(e.direction) : e[k]}</dd></div>)}
            {e.free_text && <div><dt>Notes</dt><dd className="an-text">{e.free_text}</dd></div>}
          </dl>
        )}
      <p className="small muted">
        Logged {e.author_name ? `by ${e.author_name} ` : ""}on {day(e.created_at)}.{" "}
        {group ? `Everyone in ${group} can read it.` : "Only you can see it."}
        {e.sealed_at && ` Time-stamped on ${day(e.sealed_at)}, so you can show later that you had it by then.`}
      </p>
      {e.mine && <Comparing e={e} />}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      {e.mine && (
        <div>
          <ConfirmButton label="Delete" question="Delete this result? Its matches end too, unless you already shared names." yesLabel="Delete it"
            onConfirm={async () => {
              try {
                await anomaly.remove(e.id);
              } catch (ex) {
                setErr(errText(ex, "That was not deleted. Please try again."));
                return;
              }
              invalidate(["anomaly"]);
              toast({ message: "Deleted.", tone: "success" });
              router.push("/anomaly-drawer");
            }} />
        </div>
      )}
    </div>
  );
}
