"use client";
import "@/styles/securemsg.css";
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "@/lib/auth/AuthProvider";
import { account } from "@/lib/api";
import { securemsg, type SecureConfig } from "@/lib/api/securemsg";
import type { SecureDevice } from "@/lib/securemsg/client";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { DeviceSetup } from "@/components/securemsg/DeviceSetup";
import { useDevice } from "@/components/securemsg/bits";
import { useIdleLock } from "@/components/securemsg/useIdleLock";
import { Skeleton } from "@/components/kit";

// The inbox loads after the device is unlocked.
const SecureInbox = lazy(() => import("@/components/securemsg/SecureInbox").then((m) => ({ default: m.SecureInbox })));
const PendingDevice = lazy(() => import("@/components/securemsg/PendingDevice").then((m) => ({ default: m.PendingDevice })));
const loading = <Skeleton variant="card" count={2} label="Loading secure messages" />;

/** What this protects and what it does not. Kept in step with docs/security/WEB_CLIENT.md. */
function About() {
  return (
    <>
      <p className="notice sm-intro" role="note">New, and not yet checked by outside security experts. If a leak would do serious harm, do not rely on it alone.</p>
      <details className="sm-about">
        <summary>What this protects, and what it does not</summary>
        <ul>
          <li>Messages are encrypted in this browser. Only the devices of the people you write to can open them. Agora keeps the encrypted copy until it is picked up, then deletes it.</li>
          <li>Agora still sees who writes to whom and when, roughly how long a message is, and who is in which group.</li>
          <li>The first time you write to someone, you rely on Agora to give you the right keys. Comparing the safety number settles that. After that, a changed key stops sending until you decide.</li>
          <li>Whoever gets both a device&rsquo;s stored data and its passphrase can read the messages on it. They could also open encrypted messages they recorded earlier (there is no &ldquo;forward secrecy&rdquo;).</li>
          <li>This page itself comes from Agora each time you open it, so you trust Agora to send the honest version.</li>
          <li>Disappearing messages are deleted by the devices that got them. Nothing stops someone from copying one first.</li>
        </ul>
      </details>
    </>
  );
}

export default function SecureMessagesPage() {
  const { session, ready } = useAuth();
  // The Agora user id (what the server puts in sender_user_id), not the sign-in subject, which can differ with OIDC.
  const me = useApi(() => (session ? account.me() : Promise.resolve(null)), [session?.userId]);
  const userId = me.data?.user_id ?? "";
  const config = useApi(() => securemsg.config(), []);
  // Disappearing messages go on time even while this device is locked.
  useEffect(() => {
    const purge = () => void import("@/lib/securemsg/vault").then((v) => v.purgeExpired()).catch(() => undefined);
    purge();
    const t = setInterval(purge, 60_000);
    return () => clearInterval(t);
  }, []);
  return (
    <>
      <PageHeader title="Secure messages" subtitle="Private one-to-one and small-group messages that Agora cannot read." actions={<PreviewTag />} showSubtitleOnPhone />
      <About />
      {!ready || (session && me.loading) ? loading : !userId ? <p className="muted">Sign in to use secure messages.</p>
        : <Async state={config}>{(cfg) => <Device key={userId} userId={userId} config={cfg} />}</Async>}
    </>
  );
}

/** Locked (or not set up), or open. A change of member starts again from locked. */
function Device({ userId, config }: { userId: string; config: SecureConfig }) {
  const [open, setOpen] = useState<{ device: SecureDevice; note: string | null } | null>(null);
  const [why, setWhy] = useState<string | null>(null);
  const current = useRef<SecureDevice | null>(null);
  const lock = useCallback((reason: string | null) => {
    current.current?.close();
    current.current = null;
    setOpen(null);
    setWhy(reason);
  }, []);
  useEffect(() => () => { current.current?.close(); }, []);
  const ready = useCallback((device: SecureDevice, note?: string) => {
    device.onGone = (s) => lock(s === "erased" ? "This device was removed in another tab." : "Locked in another tab.");
    current.current = device;
    setWhy(null);
    setOpen({ device, note: note ?? null });
  }, [lock]);
  if (!open) return <>{why && <p className="notice" role="status">{why}</p>}<DeviceSetup userId={userId} config={config} onReady={ready} /></>;
  return <Unlocked device={open.device} note={open.note} config={config} onLock={lock} />;
}

function Unlocked({ device, note, config, onLock }: { device: SecureDevice; note: string | null; config: SecureConfig; onLock: (reason: string | null) => void }) {
  useDevice(device);
  useIdleLock(device.state.prefs.idle_minutes, () => onLock("Locked because nothing happened for a while."));
  useEffect(() => {
    const t = setInterval(() => void device.purge().catch(() => 0), 20_000);
    return () => clearInterval(t);
  }, [device]);
  const byHand = () => {
    void import("@/lib/securemsg/db").then((db) => db.signal(device.vault.owner, device.vault, "locked"));
    onLock(null);
  };
  const removed = async () => {
    await (await import("@/lib/securemsg/vault")).Vault.erase(device.userId);
    onLock("This device and its messages were removed from this browser.");
  };
  return (
    <Suspense fallback={loading}>
      {device.state.device_state === "pending"
        ? <PendingDevice device={device} waitHours={config.recovery_wait_hours} onLock={byHand} onRemoved={() => void removed()} />
        : <SecureInbox device={device} config={config} note={note} onLock={byHand} onRemoved={() => void removed()} />}
    </Suspense>
  );
}
