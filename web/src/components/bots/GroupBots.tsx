"use client";
// Bots in one group. Members see what each bot can read and can allow it their own messages; admins add, set up and
// remove them. Mounted only while the bots module is on.
import { useState } from "react";
import { bots } from "@/lib/api";
import type { Bot, InstalledBot } from "@/lib/api/bots";
import { useQuery } from "@/lib/useApi";
import { BotDmButton } from "@/components/BotDmButton";
import { ConfirmButton } from "@/components/Confirm";
import { Avatar, BottomSheet, EmptyState, ErrorState, SectionHeading, Skeleton, SwitchRow, toast } from "@/components/kit";
import { BotAbout, BotTags, slash } from "./BotInfo";
import { changedSettings, initialSettings, SettingsFields } from "./SettingsFields";

export const errorText = (e: unknown) => (e instanceof Error && e.message ? e.message : "That did not work. Try again.");

export function GroupBots({ groupId, admin }: { groupId: string; admin: boolean }) {
  const list = useQuery(["bots", groupId], () => bots.forGroup(groupId));
  const [adding, setAdding] = useState(false);
  return (
    <section className="gsection" aria-labelledby="bots-h">
      <div className="spread">
        <SectionHeading id="bots-h" glyph="auto">Bots</SectionHeading>
        {admin && <button type="button" className="btn btn-sm" onClick={() => setAdding(true)}>Add a bot</button>}
      </div>
      {list.error ? <ErrorState compact message={list.error} onRetry={list.reload} />
        : list.loading || !list.data ? <Skeleton variant="row" count={2} />
          : list.data.length === 0 ? <EmptyState compact glyph="auto" title="No bots in this group"
            text={admin ? "Add one to post new papers, run a reading group or swap skills." : "A group admin can add one."} />
            : (
              <ul className="plain stack">
                {list.data.map((b) => <BotRow key={b.id} groupId={groupId} bot={b} admin={b.can_manage ?? admin} onChange={list.reload} />)}
              </ul>
            )}
      {admin && <AddBot groupId={groupId} open={adding} onClose={() => setAdding(false)} installed={list.data ?? []} onAdded={list.reload} />}
    </section>
  );
}

function BotRow({ groupId, bot, admin, onChange }: { groupId: string; bot: InstalledBot; admin: boolean; onChange: () => void }) {
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (fn: () => Promise<unknown>, done: string) => {
    setError(null);
    try {
      await fn();
      toast(done);
      onChange();
    } catch (e) {
      setError(errorText(e));
    }
  };
  return (
    <li className="card stack" aria-label={bot.name}>
      <div className="spread">
        <div className="row">
          <Avatar name="" kind="agent" size="md" />
          <strong>{bot.name}</strong>
          <BotTags bot={bot} />
        </div>
        {bot.status === "active" && <BotDmButton botId={bot.id} botName={bot.name} />}
      </div>
      {bot.description && <p className="small muted flush">{bot.description}</p>}
      {bot.paused && <p className="notice flush">{bot.paused}</p>}
      {bot.shadowed_commands && bot.shadowed_commands.length > 0 && (
        <p className="notice flush">Another bot here already answers {bot.shadowed_commands.map(slash).join(", ")}. Write @{bot.handle} to reach this one.</p>
      )}
      {bot.shares_all_messages && (
        <SwitchRow label={`Share my messages with ${bot.name}`} hint="Off: it only gets what you address to it." checked={!!bot.my_messages_shared}
          onChange={(e) => void run(() => bots.share(groupId, bot.id, e.target.checked), "Saved")} />
      )}
      <BotAbout bot={bot} />
      {bot.config_labels && bot.config_labels.length > 0 && (
        <dl className="small flush">{bot.config_labels.map((c) => <div key={c.label} className="row"><dt className="muted">{c.label}:</dt><dd className="flush">{c.value}</dd></div>)}</dl>
      )}
      {bot.installed_by && <p className="small muted flush">Added by {bot.installed_by}.</p>}
      {admin && (
        <div className="row">
          {(bot.settings_schema?.length ?? 0) > 0 && <button type="button" className="btn btn-sm" onClick={() => setEditing(true)}>Settings</button>}
          <ConfirmButton label="Remove" question={`Remove ${bot.name} from this group?`} yesLabel="Remove"
            onConfirm={() => run(() => bots.uninstall(groupId, bot.id), `${bot.name} was removed`)} />
        </div>
      )}
      {error && <p role="alert" className="alert alert-error flush">{error}</p>}
      <BottomSheet open={editing} onClose={() => setEditing(false)} title={`${bot.name} settings`}>
        <ConfigForm bot={bot} config={bot.config} submitLabel="Save settings" onSubmit={async (changes) => {
          await bots.configure(groupId, bot.id, changes);
          toast("Settings saved");
          setEditing(false);
          onChange();
        }} />
      </BottomSheet>
    </li>
  );
}

function ConfigForm({ bot, config, submitLabel, onSubmit }: {
  bot: Bot; config?: Record<string, unknown>; submitLabel: string; onSubmit: (changes: Record<string, unknown>) => Promise<void>;
}) {
  const fields = bot.settings_schema ?? [];
  const [before] = useState(() => initialSettings(fields, config));
  const [values, setValues] = useState(before);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <form className="stack" onSubmit={async (ev) => {
      ev.preventDefault();
      setBusy(true);
      setError(null);
      try {
        await onSubmit(changedSettings(fields, before, values));
      } catch (e) {
        setError(errorText(e));
      } finally {
        setBusy(false);
      }
    }}>
      <SettingsFields fields={fields} values={values} onChange={setValues} idPrefix={`bot-${bot.id}`} />
      {error && <p role="alert" className="alert alert-error flush">{error}</p>}
      <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Working…" : submitLabel}</button>
    </form>
  );
}

function AddBot({ groupId, open, onClose, installed, onAdded }: {
  groupId: string; open: boolean; onClose: () => void; installed: InstalledBot[]; onAdded: () => void;
}) {
  const [picked, setPicked] = useState<Bot | null>(null);
  const close = () => { setPicked(null); onClose(); };
  return (
    <BottomSheet open={open} onClose={close} title={picked ? `Add ${picked.name}` : "Add a bot"}>
      {picked ? (
        <div className="stack">
          <p className="small flush">{picked.description}</p>
          <BotAbout bot={picked} />
          {picked.permissions?.warning && <p className="alert alert-warning flush">{picked.permissions.warning}</p>}
          <ConfigForm bot={picked} submitLabel="Add to group" onSubmit={async (config) => {
            await bots.install(groupId, { bot_id: picked.id, config });
            toast(`${picked.name} was added`);
            close();
            onAdded();
          }} />
          <button type="button" className="btn btn-ghost" onClick={() => setPicked(null)}>Back to the list</button>
        </div>
      ) : <Directory installed={installed} onPick={setPicked} />}
    </BottomSheet>
  );
}

function Directory({ installed, onPick }: { installed: InstalledBot[]; onPick: (b: Bot) => void }) {
  const dir = useQuery(["bots", "directory"], () => bots.directory());
  if (dir.error) return <ErrorState compact message={dir.error} onRetry={dir.reload} />;
  if (!dir.data) return <Skeleton variant="row" count={3} />;
  const here = new Set(installed.map((b) => b.id));
  const rest = dir.data.filter((b) => !here.has(b.id));
  if (!rest.length) return <EmptyState compact glyph="auto" title="Every available bot is already here" />;
  return (
    <ul className="plain stack">
      {rest.map((b) => (
        <li key={b.id} className="card stack" aria-label={b.name}>
          <div className="spread">
            <span className="row"><strong>{b.name}</strong><BotTags bot={b} /></span>
            <button type="button" className="btn btn-sm" onClick={() => onPick(b)} aria-label={`Choose ${b.name}`}>Choose</button>
          </div>
          <p className="small muted flush">{b.description}</p>
        </li>
      ))}
    </ul>
  );
}
