"use client";
import { Async } from "@/components/ui";
import { BriefFeed } from "@/components/business/Briefs";
import { CreateOrg } from "@/components/business/CreateOrg";
import { Directory } from "@/components/business/Directory";
import { MemberSide, MyOrgs } from "@/components/business/MemberSide";
import { PlansSection, PromiseList } from "@/components/business/Plans";
import { Section } from "@/components/business/Section";
import s from "@/components/business/business.module.css";
import { business } from "@/lib/api/business";
import { useApi } from "@/lib/useApi";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { TabPanel, Tabs } from "@/components/kit";
import { Glyph } from "@/components/Glyph";

type Tab = "explore" | "you" | "orgs";

export default function BusinessPage() {
  const asked = useSearchParams()?.get("tab");
  const [tab, setTab] = useState<Tab>(() => (["you", "orgs"].find((t) => t === asked) as Tab | undefined) ?? "explore");
  const plans = useApi(() => business.plans());
  const me = useApi(() => business.me());
  // What waits for this member is counted on the tab, so it is not missed behind it.
  const count = (n: number | undefined) => (n ? ` (${n})` : "");
  const tabs = [{ id: "explore", label: "Explore" }, { id: "you", label: `My contacts${count(me.data?.intros.filter((i) => i.status === "pending" && i.open).length)}` },
    { id: "orgs", label: `For organisations${count(me.data?.orgs.filter((o) => !o.accepted).length)}` }];
  return (
    <>
      <header className={s.hero}>
        <div>
          <p className={s.eyebrow}>Agora for startups and businesses</p>
          <h1 className={s.title}>Meet researchers <em>on their terms</em>.</h1>
          <p className={s.lede}>
            Members join Agora free, always, and that includes using it through AI. Startups and businesses get a page,
            post briefs, and meet the people who raise their hand. Paid plans add seats and a small number of intro
            requests to members who said yes to them.
          </p>
        </div>
        <Glyph k="market" className={s.mark} />
      </header>

      <Tabs base="biz" label="Business" items={tabs} value={tab} onChange={(t) => setTab(t as Tab)} />
      <TabPanel base="biz" id={tab}>
        {tab === "explore" && <>
      <Section num="01" glyph="make" title="Startups and businesses" id="directory" lede="Pages from organisations on Agora. Open one to see what they are working on and what they need.">
        <Directory />
      </Section>
      <Section num="02" glyph="chance" title="Open briefs" id="briefs"
        lede="What organisations are looking for. Briefs that match your fields come first; that ranking happens on your side and the organisation never sees who looked.">
        <BriefFeed />
      </Section>
      <Section num="03" glyph="promise" title="Our promise to members" id="promise"
        lede="Organisations pay for reach that members allow, never for members' data. Nothing below is for sale at any price.">
        <p className="small"><span className={s.free}>Members pay CAD 0.</span> Profiles use pen names; an organisation only learns about you when you act first.</p>
        <Async state={plans}>{(info) => <PromiseList items={info.never_for_sale} />}</Async>
      </Section>
        </>}
        {tab === "you" && <>
      <Section num="01" glyph="bond" title="Intros and your settings" id="intros" lede="Business intros are off unless you turn them on, per kind of request. One tap stops them all.">
        <MemberSide />
      </Section>
        </>}
        {tab === "orgs" && <>
      <Section num="01" glyph="new" title="Your organisation" id="start" lede="Create a page for your startup or company. You need to be a confirmed adult member.">
        <Async state={me}>{(m) => <MyOrgs me={m} onChange={me.reload} />}</Async>
        <CreateOrg />
      </Section>
      <Section num="02" glyph="money" title="Plans for organisations" id="plans" lede="Startups list free. Paid plans add seats, briefs and a capped number of intro requests.">
        <PlansSection />
      </Section>
        </>}
      </TabPanel>
    </>
  );
}
