"use client";
// "Your data": download everything, deactivate, delete with a 30-day grace period (and cancel), or delete now.
// API: lib/api/privacy.ts (services/agora/modules/account).
import { formatDay } from "@/lib/format";
import { useEffect, useRef, useState } from "react";
import { privacy, type Lifecycle } from "@/lib/api/privacy";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth/AuthProvider";
import { Async } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { ActionItem, ActionList, BottomSheet } from "@/components/kit";
import { SettingsRow } from "@/components/settings/Rows";
import { useT } from "@/lib/i18n";
import { isReauthRequired } from "@/lib/vault/keyChange";
import { LocalSecureMessages } from "@/components/securemsg/LocalCopy";
import { AboutMyData } from "./AboutMyData";
import { REAUTH_ASK, ReauthAsk } from "./ReauthAsk";
import { forgetWrappedIdentity } from "@/lib/vault/crypto";

function day(iso: string): string {
  return formatDay(iso);
}

export function DataControlsSection() {
  const state = useApi(() => privacy.lifecycle());
  const t = useT();
  return (
    <section id="data" className="card stack" aria-labelledby="data-h">
      <h2 id="data-h" className="sr-only">{t("settings.data.title")}</h2>
      <Async state={state}>{(l) => <Controls life={l} onChange={state.setData} />}</Async>
    </section>
  );
}

function Controls({ life, onChange }: { life: Lifecycle; onChange: (l: Lifecycle) => void }) {
  const { signOut, session } = useAuth();
  const [msg, setMsg] = useState<string | null>(null);
  const [reauth, setReauth] = useState(false);
  const [typed, setTyped] = useState("");
  const [flow, setFlow] = useState<"choose" | "later" | "now" | null>(null);
  const t = useT();
  // Whose secure messages this browser holds. Asked when the delete form opens: once the account is gone nobody can say.
  const secureCopy = useRef<Promise<(() => Promise<void>) | null> | null>(null);
  useEffect(() => {
    if (flow !== "now") return;
    secureCopy.current = import("@/lib/securemsg/forget").then(async (l) => { const o = await l.localOwner(); return o ? () => l.forgetLocal(o) : null; }).catch(() => null);
  }, [flow]);
  const word = t("settings.data.confirmWord");
  const fail = (e: unknown) => {
    // Export and instant delete need a sign-in from the last few minutes (audit N16). Ask before leaving the page
    // (review R4): the member may want to finish something here first; sign-in brings them back to this page.
    setReauth(false);
    if (isReauthRequired(e)) {
      setMsg(REAUTH_ASK);
      setReauth(true);
      return;
    }
    setMsg(e instanceof Error ? e.message : "Something went wrong. Please try again.");
  };

  async function download() {
    setMsg("Preparing your data…");
    try {
      const { blob, filename } = await privacy.exportFile();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
      setMsg("Your data is downloaded. The file lists what it holds and what to export elsewhere.");
    } catch (e) { fail(e); }
  }

  const status = (
    <>
      <p role="status" className="small muted st-status">{msg}</p>
      {reauth && <ReauthAsk onCancel={() => { setReauth(false); setMsg(null); }} />}
    </>
  );

  return (
    <>
      {life.deletion_scheduled_at && (
        <div className="alert" role="alert">
          <p style={{ margin: 0 }}>Your account will be deleted on <strong>{day(life.deletion_scheduled_at)}</strong>. Until then it is hidden.</p>
          <div className="row">
            <button type="button" className="btn btn-sm btn-primary" onClick={async () => {
              try { onChange(await privacy.cancelDeletion()); setMsg("Deletion cancelled. Welcome back."); } catch (e) { fail(e); }
            }}>Keep my account</button>
          </div>
        </div>
      )}
      {life.status === "deactivated" && !life.deletion_scheduled_at && (
        <div className="alert" role="alert">
          <p style={{ margin: 0 }}>Your account is deactivated: your profile is hidden and chat and feed are paused.</p>
          <div className="row">
            <button type="button" className="btn btn-sm btn-primary" onClick={async () => {
              try { onChange(await privacy.reactivate()); setMsg("Your account is active again."); } catch (e) { fail(e); }
            }}>Reactivate my account</button>
          </div>
        </div>
      )}

      <AboutMyData />

      <div className="st-item">
        <div className="st-item-text">
          <h3 className="st-sub">Download your data</h3>
          <p className="small muted">One file with everything Agora holds about you, your chat messages and feed posts where available, and a list of what is included.</p>
        </div>
        <button type="button" className="btn btn-sm" onClick={download}>{t("settings.data.download")}</button>
      </div>

      {life.status !== "deactivated" && (
        <div className="st-item">
          <div className="st-item-text">
            <h3 className="st-sub">Take a break</h3>
            <p className="small muted">Deactivating hides your profile and pauses your chat and feed accounts. Nothing is deleted. Sign in any time to come back.</p>
          </div>
          <ConfirmButton label="Deactivate my account" question="Hide your account until you sign in again?" yesLabel="Deactivate" danger={false}
            onConfirm={async () => {
              try { await privacy.deactivate(); signOut(); } catch (e) { fail(e); }
            }} />
        </div>
      )}

      <div className="st-inrows">
        <SettingsRow danger glyph="erase" title={t("settings.data.del.row")} expanded={flow !== null}
          summary={t(life.deletion_scheduled_at ? "settings.data.del.rowScheduled" : "settings.data.del.rowSummary")}
          onClick={() => { setFlow(life.deletion_scheduled_at ? "now" : "choose"); setTyped(""); }} />
      </div>
      {flow === null && status}

      {/* M69: one row opens a staged flow: choose how, then confirm. Grace-period deletion needs a second tap;
          deleting at once needs the typed confirm word (and a recent sign-in, checked by the server). */}
      <BottomSheet open={flow !== null} onClose={() => setFlow(null)} width={480}
        title={t(flow === "now" ? "settings.data.del.titleNow" : flow === "later" ? "settings.data.del.titleLater" : "settings.data.del.row")}>
        {flow === "choose" && (
          <div className="stack">
            <p className="small muted">{t("settings.data.del.linked")}</p>
            <ActionList label={t("settings.data.del.how")}>
              <ActionItem glyph="wait" onClick={() => setFlow("later")}>
                <span className="st-opt"><strong>{t("settings.data.del.later")}</strong><span className="small muted">{t("settings.data.del.laterHint")}</span></span>
              </ActionItem>
              <ActionItem glyph="erase" danger onClick={() => setFlow("now")}>
                <span className="st-opt"><strong>{t("settings.data.del.now")}</strong><span className="small muted">{t("settings.data.del.nowHint")}</span></span>
              </ActionItem>
            </ActionList>
          </div>
        )}
        {flow === "later" && (
          <div className="stack">
            <p>{t("settings.data.del.laterText")}</p>
            <LocalSecureMessages />
            <div className="st-sheet-actions">
              <button type="button" className="btn btn-ghost" onClick={() => setFlow("choose")}>{t("settings.data.del.back")}</button>
              <button type="button" className="btn btn-danger" onClick={async () => {
                try {
                  const r = await privacy.scheduleDeletion();
                  onChange({ status: "deactivated", deactivated_at: life.deactivated_at ?? new Date().toISOString(), deletion_scheduled_at: r.deletion_scheduled_at });
                  setFlow(null);
                  setMsg(t("settings.data.del.scheduled"));
                  signOut();
                } catch (e) { fail(e); }
              }}>{t("settings.data.del.laterConfirm")}</button>
            </div>
            {status}
          </div>
        )}
        {flow === "now" && (
          <form className="stack" onSubmit={async (e) => {
            e.preventDefault();
            if (typed !== word) return;
            try {
              await privacy.deleteNow();
              // The account is gone: its vault key copy (review R2) and its secure messages in this browser go too.
              if (session?.userId) await forgetWrappedIdentity(session.userId).catch(() => undefined);
              await secureCopy.current?.then((forget) => forget?.()).catch(() => undefined);
              signOut();
            } catch (err) { fail(err); }
          }}>
            <div className="field">
              <label htmlFor="del-now-confirm">{t("settings.data.deleteLabel", { word })}</label>
              <span className="hint">{t("settings.data.deleteHint")}</span>
              <input id="del-now-confirm" type="text" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
            </div>
            <div className="st-sheet-actions">
              {!life.deletion_scheduled_at && <button type="button" className="btn btn-ghost" onClick={() => setFlow("choose")}>{t("settings.data.del.back")}</button>}
              <button className="btn btn-danger" type="submit" disabled={typed !== word}>{t("settings.data.delete")}</button>
            </div>
            {status}
          </form>
        )}
      </BottomSheet>
    </>
  );
}
