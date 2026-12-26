"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useApi } from "@/lib/useApi";
import { PreviewTag } from "@/components/FeatureScreen";
import { Async, EmptyState, PageHeader } from "@/components/ui";
import { workspaces, type Features, type MineRow } from "./api";
import { CreateFlow } from "./CreateFlow";
import { WorkspacePage } from "./WorkspacePage";
import { money, stateWords, statusTone } from "./words";
import "./workspaces.css";

const e = encodeURIComponent;
export const listHref = "/workspaces";
export const pageHref = (id: string, tab?: string) => `/workspaces?w=${e(id)}${tab ? `&tab=${tab}` : ""}`;

/** The three views of this route, kept in the address: the list, one workspace (?w=) and the guided order (?new=). */
export function WorkspacesScreen() {
  const params = useSearchParams();
  const router = useRouter();
  const mine = useApi(() => workspaces.mine(), []);
  const id = params.get("w");
  const order = params.get("new");
  if (id) return <WorkspacePage key={id} id={id} tab={params.get("tab") ?? "overview"} onTab={(t) => router.replace(pageHref(id, t), { scroll: false })} onGone={mine.reload} />;
  return (
    <>
      <PageHeader title={order === null ? "Workspaces" : "New workspace"} actions={<PreviewTag />}
        back={order === null ? undefined : { href: listHref, label: "Workspaces" }}
        subtitle="A private server for your group: files, notebooks, code and tools in one place." />
      <Async state={mine} skeleton="row">
        {(m) => {
          const row = order === null ? undefined : m.groups.find((g) => g.group_id === order);
          return row && row.role === "admin" && !row.workspace
            ? <CreateFlow group={row} features={m.features} onDone={(wid) => { mine.reload(); router.push(pageHref(wid)); }} />
            : <GroupList rows={m.groups} features={m.features} />;
        }}
      </Async>
    </>
  );
}

/** What an admin can do here, by "renting is open" and "own machines are open". */
const WAYS: Record<string, string> = {
  "true-true": "Rent a server through Agora, or connect a machine that the group already owns.",
  "true-false": "Rent a server through Agora.",
  "false-true": "Connect a machine that the group already owns. Renting a server is not open yet.",
  "false-false": "Setting up a workspace is not open yet.",
};

function GroupList({ rows, features }: { rows: MineRow[]; features: Features }) {
  if (rows.length === 0) {
    return <EmptyState k="place" title="Workspaces belong to groups" text="Join or start a group first. Its admins can then set up a private server for everyone in it."
      actions={[{ label: "Find a group", href: "/groups/explore" }]} />;
  }
  const withOne = rows.filter((r) => r.workspace);
  const without = rows.filter((r) => !r.workspace);
  return (
    <div className="stack">
      <section className="card" aria-label="Your groups' workspaces">
        <h2>Your groups&rsquo; workspaces</h2>
        {withOne.length === 0 && <p className="muted">None of your groups has a workspace yet.</p>}
        <ul className="ws-list">{withOne.map((r) => <ExistingRow key={r.group_id} r={r} />)}</ul>
      </section>
      {without.length > 0 && (
        <section className="card" aria-label="Groups without a workspace">
          <h2>Groups without a workspace</h2>
          <p className="small muted">{WAYS[`${features.renting}-${features.own_server}`]} A group can have one workspace at a time.</p>
          <ul className="ws-list">
            {without.map((r) => (
              <li key={r.group_id}>
                <strong>{r.group_name}</strong>
                {!features.renting && !features.own_server ? null : r.role === "admin"
                  ? <Link className="btn btn-sm btn-primary" href={`/workspaces?new=${e(r.group_id)}`} aria-label={`Set up a workspace for ${r.group_name}`}>Set up</Link>
                  : <span className="small muted">Only a group admin can set one up</span>}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function ExistingRow({ r }: { r: MineRow }) {
  const ws = r.workspace!;
  const words = stateWords(ws, r.role === "admin");
  return (
    <li>
      <div>
        <strong><Link href={pageHref(ws.id)}>{r.group_name}</Link></strong> <span className={statusTone(ws.state)}>{words.label}</span>
        <p className="small muted">{ws.template_label} · {ws.provider === "own_server" ? "the group's own server" : `${money(ws.monthly_price_minor, ws.currency)} a month`}</p>
        <p className="small">{words.todo ?? words.now}</p>
      </div>
      <Link className="btn btn-sm" href={pageHref(ws.id)} aria-label={`Open the workspace of ${r.group_name}`}>Open</Link>
    </li>
  );
}
