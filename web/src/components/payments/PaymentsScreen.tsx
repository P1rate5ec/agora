"use client";
import { useId, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { groups } from "@/lib/api";
import { payments, type PayConfig, type Wallet } from "@/lib/api/payments";
import { moneyText } from "@/lib/money";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { EmptyState, Select, TabPanel, Tabs } from "@/components/kit";
import { canPay, ModeBanner, usePeople } from "./bits";
import { Plans } from "./Plans";
import { GroupShares, MyShares } from "./Shares";
import { Statement } from "./Statement";
import { TopUps } from "./TopUps";
import { TopUpSheet } from "./TopUpSheet";
import { WalletPanel } from "./WalletPanel";
import s from "./payments.module.css";

type Tab = "mine" | "groups" | "pool";

/** /payments: my wallet, my groups' wallets and split plans, and the shared pool. `?group=` opens a group. */
export function PaymentsScreen() {
  const router = useRouter();
  const q = useSearchParams();
  const group = q.get("group") ?? "";
  const asked = q.get("tab");
  const tab: Tab = group || asked === "groups" ? "groups" : asked === "pool" ? "pool" : "mine";
  const config = useApi(() => payments.config(), []);
  const go = (t: string) => router.replace(t === "mine" ? "/payments" : `/payments?tab=${t}`, { scroll: false });
  return (
    <>
      <PageHeader title="Wallet and split plans" topBarTitle="Wallet" subtitle="Your wallet, your groups' wallets, and monthly costs shared fairly." actions={<PreviewTag />} />
      <Tabs sticky className={s.tabs} base="pay" label="Wallets" value={tab} onChange={go} items={[{ id: "mine", label: "Mine" }, { id: "groups", label: "Groups" }, { id: "pool", label: "Shared pool" }]} />
      <Async state={config}>
        {(c) => (
          <TabPanel base="pay" id={tab} className="stack">
            <ModeBanner config={c} />
            {tab === "mine" ? <Mine config={c} /> : tab === "groups" ? <Groups config={c} group={group} /> : <PoolPart config={c} />}
          </TabPanel>
        )}
      </Async>
    </>
  );
}

const pick = (list: Wallet[], currency: string | null) => list.find((w) => w.currency === currency) ?? list[0];

function Mine({ config }: { config: PayConfig }) {
  const list = useApi(() => payments.myWallets(), []);
  const [currency, setCurrency] = useState<string | null>(null);
  const [part, setPart] = useState("statement");
  const [turn, setTurn] = useState(0); // money moved: read the lists below again
  const moved = () => { list.reload(); setTurn((n) => n + 1); };
  return (
    <>
      <MyShares config={config} onPaid={moved} />
      <Async state={list}>
        {(ws) => {
          const w = pick(ws, currency);
          if (!w) return <EmptyState glyph="pay" title="No wallet yet" />;
          return (
            <>
              <WalletPanel wallets={ws} wallet={w} onPick={setCurrency} name="My wallet" whose="your own wallet" canManage config={config} open={payments.myWallet} onReload={list.reload} />
              <Tabs base="mine" label="My wallet details" value={part} onChange={setPart} items={[{ id: "statement", label: "Statement" }, { id: "topups", label: "Top-ups" }]} />
              <TabPanel base="mine" id={part}>
                {part === "statement" ? <Statement key={`${w.wallet_id}:${turn}`} walletId={w.wallet_id} currency={w.currency} /> : <TopUps key={w.wallet_id} walletId={w.wallet_id} onChange={list.reload} />}
              </TabPanel>
            </>
          );
        }}
      </Async>
    </>
  );
}

function Groups({ config, group }: { config: PayConfig; group: string }) {
  const id = useId();
  const router = useRouter();
  const list = useApi(() => groups.mine(), []);
  return (
    <Async state={list} skeletonCount={1} empty={(d) => d.length === 0}
      emptyState={<EmptyState glyph="group" title="You are not in a group yet" text="Each group has its own wallet, and can share monthly costs between its members." actions={[{ label: "Find a group", href: "/groups" }]} />}>
      {(gs) => {
        const chosen = gs.find((g) => g.id === group)?.id ?? (group ? group : gs[0]!.id);
        return (
          <div className="stack">
            <div className="field" style={{ maxWidth: 420 }}><label htmlFor={id}>Group</label>
              <Select id={id} value={chosen} onChange={(v) => router.replace(`/payments?group=${encodeURIComponent(v)}`, { scroll: false })} options={gs.map((g) => ({ value: g.id, label: g.name }))} /></div>
            <GroupMoney key={chosen} groupId={chosen} config={config} />
          </div>
        );
      }}
    </Async>
  );
}

const PARTS = [{ id: "shares", label: "Who has paid" }, { id: "plans", label: "Split plans" }, { id: "statement", label: "Statement" }, { id: "topups", label: "Top-ups" }];

function GroupMoney({ groupId, config }: { groupId: string; config: PayConfig }) {
  const state = useApi(() => payments.groupWallets(groupId), [groupId]);
  const people = usePeople(groupId);
  const [currency, setCurrency] = useState<string | null>(null);
  const [part, setPart] = useState("shares");
  const [turn, setTurn] = useState(0);
  const moved = () => { state.reload(); setTurn((n) => n + 1); };
  return (
    <Async state={state}>
      {(g) => {
        const w = pick(g.wallets, currency);
        if (!w) return <EmptyState glyph="pay" title="No wallet yet" />;
        const common = { groupId, people, admin: g.can_manage, archived: g.archived, config, onChange: moved };
        return (
          <div className="stack">
            {g.archived && <p className={`alert alert-warning ${s.warn}`} role="status" style={{ margin: 0 }}>This group is archived. No money can be added and no shares are asked for. For the money still here, write to support.</p>}
            <WalletPanel wallets={g.wallets} wallet={w} onPick={setCurrency} name={`Wallet of ${g.group_name}`} whose={`the wallet of ${g.group_name}`} canManage={g.can_manage && !g.archived} archived={g.archived} config={config}
              open={(c) => payments.groupWallet(groupId, c)} onReload={state.reload} />
            <Tabs base="grp" label={`Money of ${g.group_name}`} value={part} onChange={setPart} items={PARTS} />
            <TabPanel base="grp" id={part}>
              {part === "shares" ? <GroupShares {...common} />
                : part === "plans" ? <Plans {...common} needsVote={g.changes_need_vote} currency={w.currency} />
                : part === "statement" ? <Statement key={`${w.wallet_id}:${turn}`} walletId={w.wallet_id} currency={w.currency} />
                : <TopUps key={w.wallet_id} walletId={w.wallet_id} onChange={state.reload} />}
            </TabPanel>
          </div>
        );
      }}
    </Async>
  );
}

function PoolPart({ config }: { config: PayConfig }) {
  const pool = useApi(() => payments.pool(), []);
  const [giving, setGiving] = useState(false);
  return (
    <Async state={pool}>
      {(p) => (
        <div className="stack">
          <section className={`card stack ${s.card}`} aria-label="Shared pool">
            <div><p className={s.label}>In the shared pool</p><p className={s.balance}>{moneyText(p.balance_minor, p.currency)}</p></div>
            <p style={{ margin: 0 }}>Members give to this pool so that nobody has to leave a group over a share they cannot pay. A group admin asks; Agora staff outside that group decide.</p>
            <div className={s.acts}><button type="button" className="btn btn-primary" disabled={!canPay(config)} onClick={() => setGiving(true)}>Give to the pool</button></div>
            <p className="small muted" style={{ margin: 0 }}>A gift is not a loan and gives no advantage on Agora. There is no tax receipt.</p>
          </section>
          <h2>What you gave</h2>
          <TopUps walletId={p.wallet_id} emptyTitle="No gifts yet" empty="Your gifts to the pool will be listed here. Only you see them." onChange={pool.reload} />
          {giving && <TopUpSheet open title="Give to the pool" onClose={() => setGiving(false)} wallet={p} config={config} into="the shared pool" />}
        </div>
      )}
    </Async>
  );
}
