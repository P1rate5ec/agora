"use client";
import Link from "next/link";
import { useState } from "react";
import { account } from "@/lib/api/account";
import { useApi, useQuery } from "@/lib/useApi";
import { Glyph } from "@/components/Glyph";
import { When } from "@/lib/format/When";
import { assists, kindLabel, type Shown } from "./api";
import { LinkOut, Words } from "./parts";
import { ReportContent } from "@/components/ReportContent";

/** The thank-yous a member chose to show (GET /assists/user/{id}). Renders nothing when there are none. */
export function ProfileBlock({ userId }: { userId: string }) {
  const first = useApi(() => assists.profile(userId).catch(() => null), [userId]);
  const me = useQuery(["account", "me"], () => account.me());
  const [extra, setExtra] = useState<{ userId: string; items: Shown[] }>({ userId, items: [] });
  const s = first.data;
  if (!s?.count) return null;
  const items = [...s.recent, ...(extra.userId === userId ? extra.items : [])];
  const more = async () => {
    const next = await assists.profile(userId, items.length).catch(() => null);
    if (next) setExtra({ userId, items: [...(extra.userId === userId ? extra.items : []), ...next.recent] });
  };
  const fields = Object.keys(s.by_giver_field);
  return (
    <section className="card stack" aria-label="Assists" style={{ marginTop: 16 }}>
      <h2 className="gh"><Glyph k="aid" />Assists</h2>
      <p className="small muted" style={{ margin: 0 }}>
        {s.count === 1 ? "1 thank-you" : `${s.count} thank-yous`} they chose to show
        {fields.length ? `, from people in ${fields.slice(0, 4).join(", ")}` : ""}.
      </p>
      <ul className="stack" style={{ margin: 0, padding: 0, listStyle: "none" }}>
        {items.map((a) => (
          <li key={a.id} className="stack" style={{ gap: 4 }}>
            <Words text={a.text} />
            <p className="small muted" style={{ margin: 0 }}>
              From {a.giver_id ? <Link href={`/profile/${encodeURIComponent(a.giver_id)}`}>{a.giver_name}</Link> : a.giver_name}
              {" "}· {kindLabel(a.context_kind)} · <When at={a.created_at} />
              {a.can_verify && <> · <Link href={`/assists/${encodeURIComponent(a.id)}`}>Check the seal</Link></>}
            </p>
            <LinkOut link={a.link} />
            <div className="row"><ReportContent surface="assists:assist" id={a.id} what="this thank-you" mine={me.data?.user_id === a.giver_id} /></div>
          </li>
        ))}
      </ul>
      {items.length < s.count && <button type="button" className="btn btn-sm" onClick={more}>Show more</button>}
      {me.data && me.data.user_id !== userId && (
        <div><Link href={`/assists?to=${encodeURIComponent(userId)}`} className="btn btn-sm">Thank them too</Link></div>
      )}
    </section>
  );
}
