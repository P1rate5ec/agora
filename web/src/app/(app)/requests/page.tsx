"use client";
import { useState } from "react";
import { useSearchParams } from "next/navigation";
import { requests } from "@/lib/api";
import type { ConnectRequest } from "@/lib/api/requests";
import { useQuery, type ApiState } from "@/lib/useApi";
import { invalidate } from "@/lib/queryCache";
import { Async, PageHeader } from "@/components/ui";
import { EmptyState, SectionHeading, PullToRefresh, TabPanel, Tabs, toast } from "@/components/kit";
import { UNDO_MS, useDeferredCommit } from "@/components/useDeferredCommit";
import { InterviewBox } from "./InterviewBox";
import { RequestCard } from "./RequestCard";
import { ConnectionRow } from "./ConnectionRow";
import "@/styles/discover.css";

type Tab = "incoming" | "sent" | "connections";
const errText = (e: unknown, fallback: string) => (e instanceof Error && e.message ? e.message : fallback);

export default function RequestsPage() {
  const asked = useSearchParams()?.get("tab");  // a notification about a new connection opens Connections
  const [tab, setTab] = useState<Tab>(asked === "sent" || asked === "connections" ? asked : "incoming");
  const incoming = useQuery(["requests", "incoming"], () => requests.list("incoming"));
  const outgoing = useQuery(["requests", "outgoing"], () => requests.list("outgoing"));
  const connections = useQuery(["connections"], () => requests.connections());
  // Accepted requests leave the pending lists, so both sides find their intro call (and its link) here.
  const calls = useQuery(["requests", "interviews"], () => requests.interviews());
  // Declines and withdrawals wait for their undo toast before they are sent (the server cannot undo them).
  const [gone, setGone] = useState<ReadonlySet<string>>(new Set());
  const deferred = useDeferredCommit();
  const hide = (id: string) => setGone((g) => new Set(g).add(id));
  const show = (id: string) => setGone((g) => { const n = new Set(g); n.delete(id); return n; });

  async function accept(r: ConnectRequest) {
    const updated = await requests.accept(r.id);
    incoming.setData((cur) => (cur ?? []).map((x) => (x.id === r.id ? updated : x)));
    // An accepted request is a new connection (Chats, group invites) and an intro call.
    invalidate(["connections"], ["requests", "interviews"], ["groups"]);
    toast({ message: `You and ${r.from_user.display_name} are connected.`, tone: "success" });
  }

  function later(r: ConnectRequest, action: "decline" | "withdraw", state: ApiState<ConnectRequest[]>) {
    const name = action === "decline" ? r.from_user.display_name : r.to_user.display_name;
    hide(r.id);
    const commit = deferred.schedule(r.id, () => {
      requests[action](r.id)
        .then((updated) => state.setData((cur) => (cur ?? []).map((x) => (x.id === r.id ? updated : x))))
        .catch((e) => {
          show(r.id);
          toast({ message: errText(e, `Could not ${action} the request. Try again.`), tone: "error" });
        });
    });
    toast({
      message: action === "decline" ? `Declined ${name}'s request.` : `Withdrew your request to ${name}.`,
      tone: "success", duration: UNDO_MS, onClose: commit,
      action: {
        label: "Undo",
        onAction: () => {
          if (deferred.cancel(r.id)) show(r.id);
          else toast(`Too late to undo: the request was already ${action === "decline" ? "declined" : "withdrawn"}.`);
        },
      },
    });
  }

  const visible = (d: ConnectRequest[] | undefined) => (d ?? []).filter((r) => !gone.has(r.id));
  const pending = (d: ConnectRequest[] | undefined) => visible(d).filter((r) => r.status === "pending").length;
  // A call already shown under its accepted request card is not listed twice.
  const onCards = new Set([...(incoming.data ?? []), ...(outgoing.data ?? [])].map((r) => r.interview?.id).filter(Boolean));
  const introCalls = (calls.data ?? []).filter((iv) => iv.kind === "pair" && (iv.jitsi_url || iv.conversation_id) && !onCards.has(iv.id));
  const introLabel = introCalls.some((iv) => iv.jitsi_url) ? "Intro calls" : "Intro chats";
  const refresh = async () => { incoming.reload(); outgoing.reload(); connections.reload(); calls.reload(); };

  const list = (state: ApiState<ConnectRequest[]>, box: "incoming" | "outgoing", empty: React.ReactNode) => (
    <Async state={state} skeleton="row" skeletonCount={3} empty={(d) => visible(d).length === 0} emptyState={empty}>
      {(d) => (
        <ul className="rq-list">
          {visible(d).map((r) => (
            <li key={r.id}>
              <RequestCard r={r} box={box} onAccept={accept}
                onDecline={(x) => later(x, "decline", state)} onWithdraw={(x) => later(x, "withdraw", state)} />
            </li>
          ))}
        </ul>
      )}
    </Async>
  );

  return (
    <div className="rq-page">
      <PageHeader title="Requests" subtitle="People who asked to connect with you, and the people you asked." />
      <PullToRefresh onRefresh={refresh}>
        <div className="rq-page">
          {introCalls.length > 0 && (
            <section aria-labelledby="rq-calls-h" className="rq-calls">
              <SectionHeading glyph="talk" id="rq-calls-h">{introLabel}</SectionHeading>
              {introCalls.map((iv) => (
                <div key={iv.id} className="rq-card">
                  <strong>{iv.other_display_name ?? "Someone"}</strong>
                  <InterviewBox iv={iv} />
                </div>
              ))}
            </section>
          )}
          <Tabs base="rq" label="Request box" value={tab} onChange={(t) => setTab(t as Tab)} sticky items={[
            { id: "incoming", label: "Incoming", count: pending(incoming.data) },
            // Waiting on others is not an alert: a quiet count (M28).
            { id: "sent", label: "Sent", count: pending(outgoing.data), countTone: "neutral" },
            { id: "connections", label: "Connections" },
          ]} />
          <TabPanel base="rq" id={tab}>
            {tab === "incoming" && list(incoming, "incoming", (
              <EmptyState glyph="bond" title="No requests waiting"
                text="When someone asks to connect, it shows up here. Good suggestions start on Discover."
                actions={[{ label: "Discover people", href: "/discover" }]} />
            ))}
            {tab === "sent" && list(outgoing, "outgoing", (
              <EmptyState glyph="send" title="Nothing sent yet"
                text="Find someone whose work fits yours and send a short note."
                actions={[{ label: "Discover people", href: "/discover" }, { label: "Search", href: "/search?type=people" }]} />
            ))}
            {tab === "connections" && (
              <Async state={connections} skeleton="row" skeletonCount={3} empty={(d) => d.length === 0}
                emptyState={<EmptyState glyph="bond" title="No connections yet" text="Accepted requests become connections, each with a private chat."
                  actions={[{ label: "Discover people", href: "/discover" }]} />}>
                {(d) => (
                  <ul className="rq-conns" aria-label="Connections">
                    {d.map((c) => <ConnectionRow key={c.user_id} c={c} />)}
                  </ul>
                )}
              </Async>
            )}
          </TabPanel>
        </div>
      </PullToRefresh>
    </div>
  );
}
