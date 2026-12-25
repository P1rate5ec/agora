"use client";
// Small shared parts of the money screens: the practice/paused banner, names, dates, and leaving for a payment page.
import { useCallback, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { account, groups } from "@/lib/api";
import type { PayConfig } from "@/lib/api/payments";
import { currentLang } from "@/lib/i18n/lang";
import { formatDay } from "@/lib/format";
import { useApi, useQuery } from "@/lib/useApi";
import s from "./payments.module.css";

/** What this server says about its payments. Nothing here is assumed: without the words from the server, no label. */
export function ModeBanner({ config }: { config: PayConfig }) {
  return (
    <>
      {config.paused && <p className={`alert alert-warning ${s.warn}`} role="status"><strong>Payments are paused.</strong> Nobody can pay or top up right now. Balances and statements stay visible.</p>}
      {config.mode_text && <p className="notice" role="note" data-mode={config.mode}>{config.mode_text}</p>}
    </>
  );
}

/** Whether a top-up can start now. */
export const canPay = (c: PayConfig): boolean => !c.paused && c.methods.some((m) => m.available);

/** A calendar day from the API ("2026-12-01"), read as that day everywhere (not as midnight UTC, the day before in the Americas). */
export function dayText(iso: string): string {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return formatDay(new Date(y!, m! - 1, d!));
}
/** "2026-12" as "December 2026". */
export function monthText(period: string): string {
  const [y, m] = period.split("-").map(Number);
  return new Date(y!, m! - 1, 1).toLocaleDateString(currentLang() === "fr" ? "fr-CA" : "en-US", { month: "long", year: "numeric" });
}

export interface Person { id: string; name: string }
export interface People { me: string; list: Person[]; name: (id: string | null) => string; ready: boolean }
/** The people (not AI agents) of a group. Someone who left keeps no name here: only that they left. */
export function usePeople(groupId: string | null): People {
  const me = useQuery(["account", "me"], () => account.me());
  const members = useApi(() => (groupId ? groups.members(groupId) : Promise.resolve([])), [groupId]);
  return useMemo(() => {
    const mine = me.data?.user_id ?? "";
    const list = (members.data ?? []).filter((m) => !m.is_agent).map((m) => ({ id: m.user_id, name: m.display_name }));
    return { me: mine, list, ready: !!members.data && !!me.data,
      name: (id) => (id && id === mine ? "You" : list.find((x) => x.id === id)?.name ?? "Former member") };
  }, [me.data, members.data]);
}

/** Go to the payment page the server gave: inside Agora (practice page) without a reload, else the partner's https page. */
export function useOpenCheckout(): (url: string) => void {
  const router = useRouter();
  return useCallback((url: string) => {
    const u = new URL(url, window.location.origin);
    if (u.pathname.startsWith("/payments/practice/")) router.push(u.pathname);
    else if (u.protocol === "https:") window.location.assign(u.href);
    else throw new Error("This payment page has no secure address, so Agora did not open it.");
  }, [router]);
}

export function useAction(): { busy: boolean; err: string | null; run: (fn: () => Promise<void>) => Promise<void>; setErr: (e: string | null) => void } {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const run = useCallback(async (fn: () => Promise<void>) => {
    setBusy(true);
    setErr(null);
    try { await fn(); } catch (x) {
      const t = x instanceof Error && x.message ? x.message : "That did not work. Try again.";
      setErr(t.charAt(0).toUpperCase() + t.slice(1));
    } finally { setBusy(false); }
  }, []);
  return { busy, err, run, setErr };
}
export function Problem({ text }: { text: string | null }) {
  return text ? <p role="alert" className="alert alert-error" style={{ margin: 0 }}>{text}</p> : null;
}
