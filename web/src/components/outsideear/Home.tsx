"use client";
import { useState } from "react";
import { outsideear } from "@/lib/api/outsideear";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";
import { SegmentedControl, toast } from "@/components/kit";
import { Advise } from "./Advise";
import { AskForm } from "./AskForm";
import { ConversationList, MyQuestions } from "./MyQuestions";
import { SafetyPanel } from "./SafetyPanel";

/** /outside-ear. The safety panel is always first; the form opens only after it has been read. */
export function OutsideEarHome() {
  const res = useApi(() => outsideear.resources(), []);
  const mine = useApi(async () => {
    const [requests, conversations] = await Promise.all([outsideear.requests(), outsideear.conversations()]);
    return { requests, conversations };
  }, []);
  const [side, setSide] = useState("ask");
  const [read, setRead] = useState(false);
  return (
    <>
      <PageHeader title="Outside Ear" subtitle="Private advice from a senior researcher with no ties we can find to your supervisor or institution." />
      <Async state={res}>
        {(r) => (
          <div className="oe">
            <SafetyPanel crisis={r.crisis} framing={r.framing} full={r} />
            <Async state={mine} skeletonCount={1}>
              {(m) => <>{m.conversations.length > 0 && <ConversationList items={m.conversations} />}</>}
            </Async>
            <SegmentedControl label="What brings you here" value={side} onChange={setSide} options={[{ value: "ask", label: "I need advice" }, { value: "advise", label: "I can advise" }]} />
            {side === "advise" ? <Advise topics={r.topics} /> : (
              <>
                {!!mine.data?.requests.length && <MyQuestions items={mine.data.requests} onChange={mine.reload} />}
                {read ? <AskForm resources={r} onSent={() => { mine.reload(); setRead(false); toast({ message: "Sent. We will tell you when someone answers.", tone: "success" }); }} /> : (
                  <section className="card stack" aria-label="Start a question">
                    <p>No adviser is told your name. What you write is what they see, so please read the box above before you start.</p>
                    <div><button type="button" className="btn btn-primary" onClick={() => setRead(true)}>I have read it, ask a question</button></div>
                  </section>
                )}
              </>
            )}
          </div>
        )}
      </Async>
    </>
  );
}
