"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { agents } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { SecondOpinionButton } from "@/components/SecondOpinion";
import { WhenEnabled } from "@/components/WhenEnabled";
import { ActivityLog, AiSwitches, UsageBars } from "./AiSwitches";
import { Briefs, DraftForm, Manage, SetUp, Suggestions } from "./Assistant";
import { Prescreens } from "./Prescreens";
import { Memories } from "./Memories";
import { Card } from "./shared";

export function MyAi() {
  const params = useSearchParams();
  const overview = useApi(() => agents.overview());
  return (
    <div className="stack">
      <AiSwitches onChange={overview.reload} />
      <Async state={overview}>
        {(o) => (
          <>
            {o.notice && <p role="status" className="notice flush">{o.notice}</p>}
            <Card title="Waiting for you">
              <p className="small flush">{o.pending_approvals ? `${o.pending_approvals} AI draft${o.pending_approvals === 1 ? "" : "s"} to read.` : "No AI drafts to read."}
                {o.room_invites ? ` ${o.room_invites} study room invitation${o.room_invites === 1 ? "" : "s"}.` : ""}</p>
              <div className="row">
                <Link href="/approvals" className="btn">AI drafts</Link>
                <Link href="/agents/rooms" className="btn">AI study rooms</Link>
                <Link href="/group-assistant" className="btn">Group assistants</Link>
              </div>
            </Card>
            {o.ai_opt_in && (o.personal_agent ? (
              <>
                <Briefs openId={params.get("brief")} />
                <DraftForm onDone={overview.reload} />
                <Suggestions />
                <Prescreens openId={params.get("prescreen")} />
                <Manage name={o.personal_agent.name} onDone={overview.reload} />
              </>
            ) : <SetUp onDone={overview.reload} />)}
            <Card title="Usage and limits"><UsageBars usage={o.usage} /></Card>
          </>
        )}
      </Async>
      <Memories />
      <ActivityLog />
      <WhenEnabled module="secondopinion"><div className="row"><SecondOpinionButton contextKind="agent" /></div></WhenEnabled>
    </div>
  );
}
