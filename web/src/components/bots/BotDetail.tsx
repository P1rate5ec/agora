"use client";
// The developer's page for one bot: settings, on/off, secret, test delivery, delivery log, delete.
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { bots } from "@/lib/api";
import type { Delivery, OwnedBot } from "@/lib/api/bots";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { Select } from "@/components/kit/Select";
import { toast } from "@/components/kit";
import { formatAbsolute } from "@/lib/format";
import { Card, Outcome, useRun } from "@/components/agents/shared";
import { BotForm, SecretOnce } from "./BotForm";
import { BotAbout, BotTags } from "./BotInfo";

const POLL_MS = 2500;
const groupsText = (n: number) => (n === 1 ? "1 group" : `${n} groups`);

export function BotDetail({ botId }: { botId: string }) {
  const q = useApi(() => bots.get(botId), [botId]);
  return <Async state={q}>{(b) => <Detail bot={b} onChange={q.reload} />}</Async>;
}

function Detail({ bot, onChange }: { bot: OwnedBot; onChange: () => void }) {
  const router = useRouter();
  const edit = useRun();
  const power = useRun();
  const [unlist, setUnlist] = useState<Parameters<typeof bots.update>[1] | null>(null);
  const save = (patch: Parameters<typeof bots.update>[1]) => edit.run(async () => {
    const out = await bots.update(bot.id, patch);
    setUnlist(null);
    if (out.removed_from_groups) toast(`Removed from ${groupsText(out.removed_from_groups)}`);
    onChange();
  }, "Saved.");
  const owner = bot.webhook_url !== undefined;
  if (!owner) {
    return <Card title={bot.name}><BotTags bot={bot} /><p className="flush">{bot.description}</p><BotAbout bot={bot} /></Card>;
  }
  return (
    <div className="stack">
      <Card title={bot.name}>
        <BotTags bot={bot} />
        <p className="small flush">Call it with <code>@{bot.handle}</code>. In {groupsText(bot.groups_count)}. {bot.delivery_health.text}</p>
        {bot.status_reason && <p className="alert alert-warning flush">{bot.status_reason}</p>}
        <div className="row">
          {bot.status === "active" ? (
            <ConfirmButton label="Turn off" question={bot.groups_count ? `Turn it off and remove it from ${groupsText(bot.groups_count)}?` : "Turn it off?"} yesLabel="Turn off"
              onConfirm={async () => { await power.run(async () => { await bots.update(bot.id, { status: "disabled" }); onChange(); }, "The bot is off."); }} />
          ) : (
            <button type="button" className="btn btn-sm" disabled={power.busy || !bot.can_enable}
              onClick={() => void power.run(async () => { await bots.update(bot.id, { status: "active" }); onChange(); }, "The bot is on.")}>Turn on</button>
          )}
        </div>
        <Outcome error={power.error} done={power.done} />
      </Card>

      <Card title="Settings">
        <BotForm bot={bot} submitLabel="Save" busy={edit.busy} onSubmit={(all) => {
          const v = { webhook_url: all.webhook_url, description: all.description, commands: all.commands, is_public: all.is_public };
          // Unlisting removes the bot from groups: ask first.
          if (bot.is_public && v.is_public === false && bot.groups_count > 0) setUnlist(v);
          else void save(v);
        }} />
        {unlist && (
          <div className="alert alert-warning stack" role="group" aria-label="Confirm unlisting">
            <p className="flush">Taking it out of the directory removes it from other people&apos;s groups ({groupsText(bot.groups_count)}).</p>
            <div className="row">
              <button type="button" className="btn btn-sm btn-danger" disabled={edit.busy} onClick={() => void save(unlist)}>Unlist and remove</button>
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => setUnlist(null)}>Cancel</button>
            </div>
          </div>
        )}
        <Outcome error={edit.error} done={edit.done} />
      </Card>

      <Secret bot={bot} onChange={onChange} />
      <Deliveries bot={bot} />

      <Card title="Delete this bot" note="This cannot be undone. It leaves every group and the name is freed.">
        <div className="row">
          <ConfirmButton label="Delete bot" question={`Delete ${bot.name} for good?`} yesLabel="Delete"
            onConfirm={async () => { await edit.run(async () => { await bots.remove(bot.id); toast(`${bot.name} was deleted`); router.push("/bots"); }); }} />
        </div>
      </Card>
    </div>
  );
}

const OVERLAP = [{ value: "0", label: "Stop the old one at once" }, { value: "1", label: "Keep the old one for 1 hour" }, { value: "24", label: "Keep the old one for a day" }, { value: "72", label: "Keep the old one for 3 days" }];

function Secret({ bot, onChange }: { bot: OwnedBot; onChange: () => void }) {
  const [hours, setHours] = useState("24");
  const [secret, setSecret] = useState<string | null>(null);
  const { error, done, run } = useRun();
  return (
    <Card title="Signing secret" note="Your server checks each message with it. Make a new one if it may have leaked.">
      {secret && <SecretOnce secret={secret} />}
      {bot.old_secret_valid_until && <p className="small muted flush">The previous secret also works until {formatAbsolute(bot.old_secret_valid_until)}.</p>}
      <div className="field"><label htmlFor="bot-overlap">The old secret</label><Select id="bot-overlap" value={hours} onChange={setHours} options={OVERLAP} /></div>
      <div className="row">
        <ConfirmButton label="New secret" question="Make a new signing secret? Your server needs it." yesLabel="Make it" danger={hours === "0"}
          onConfirm={async () => { await run(async () => { setSecret((await bots.rotate(bot.id, Number(hours))).webhook_secret); onChange(); }); }} />
      </div>
      <Outcome error={error} done={done} />
    </Card>
  );
}

function DeliveryRow({ d }: { d: Delivery }) {
  return (
    <li className="stack small">
      <span className="spread"><strong>{d.trigger_label}: {d.status_label}</strong><span className="muted">{formatAbsolute(d.created_at)}</span></span>
      <span className="muted">
        {d.attempts} {d.attempts === 1 ? "try" : "tries"}{d.http_status ? `, your server answered ${d.http_status}` : ""}{d.duration_ms != null ? ` in ${d.duration_ms} ms` : ""}. {d.reply_label}
        {d.next_attempt_at ? `. Next try ${formatAbsolute(d.next_attempt_at)}` : ""}
      </span>
      {d.problem && <span className="alert-error-text">{d.problem}</span>}
    </li>
  );
}

function Deliveries({ bot }: { bot: OwnedBot }) {
  const log = useApi(() => bots.deliveries(bot.id), [bot.id]);
  const { busy, error, done, run } = useRun();
  const waiting = !!log.data?.some((d) => d.status === "waiting");
  const reload = log.reload;
  useEffect(() => {
    if (!waiting) return;
    const t = setInterval(reload, POLL_MS);
    return () => clearInterval(t);
  }, [waiting, reload]);
  return (
    <Card title="Deliveries" note="The last 14 days. Message text is never kept here.">
      <div className="row">
        <button type="button" className="btn btn-primary" disabled={busy || bot.status !== "active"}
          onClick={() => void run(async () => { await bots.test(bot.id); reload(); }, "Test sent. The result appears below.")}>Send a test</button>
        <button type="button" className="btn btn-ghost" onClick={reload}>Refresh</button>
      </div>
      <Outcome error={error} done={done} />
      <Async state={log} empty={(d) => d.length === 0} emptyState={<p className="small muted flush">Nothing sent yet.</p>}>
        {(list) => <ul className="plain stack" aria-label="Recent deliveries">{list.map((d) => <DeliveryRow key={d.id} d={d} />)}</ul>}
      </Async>
    </Card>
  );
}
