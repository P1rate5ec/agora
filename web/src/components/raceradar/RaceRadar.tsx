"use client";
import { raceradar } from "@/lib/api/raceradar";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { Expander } from "@/components/discovery/parts";
import { GroupTabs } from "./GroupTabs";
import { Alerts } from "./Alerts";
import { Matches } from "./Matches";
import { Drafts } from "./Drafts";

const TABS = [{ id: "alerts", label: "Alerts" }, { id: "overlaps", label: "Matches" }, { id: "drafts", label: "Drafts" }];

export function RaceRadar() {
  const config = useApi(() => raceradar.config(), []);
  return (
    <Async state={config}>
      {(c) => (
        <div className="stack">
          {!c.preprints_live && <p className="notice" role="note">New preprints are not being checked yet, so no alerts will come. Drafts you add now are ready for when that starts.</p>}
          <Expander label="What leaves your device, and what Agora can see">
            <p>Your draft’s text stays with you. Your browser sends scrambled codes of its words and word pairs, and Agora
              scrambles them again with a secret key before keeping them. A copy of the database alone does not show what
              you work on. It does show the subject areas you watch.</p>
            <p>This is not perfect secrecy: whoever runs the server could test guesses of words against the codes.</p>
          </Expander>
          <GroupTabs base="rr" label="Race Radar" tabs={TABS}>
            {(group, tab) => tab === "alerts" ? <Alerts groupId={group.id} />
              : tab === "overlaps" ? <Matches groupId={group.id} admin={group.my_role === "admin"} />
              : <Drafts groupId={group.id} admin={group.my_role === "admin"} config={c} />}
          </GroupTabs>
        </div>
      )}
    </Async>
  );
}
