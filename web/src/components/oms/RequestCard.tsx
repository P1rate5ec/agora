"use client";
import { useState } from "react";
import { overmyshoulder, type HelpRequest } from "@/lib/api/overmyshoulder";
import { BlockReport } from "@/components/BlockReport";
import { ConfirmButton } from "@/components/Confirm";
import { WhenEnabled } from "@/components/WhenEnabled";
import { formatDate } from "@/lib/format";
import { CameraGate, message, openCall } from "./JoinCall";
import { RateForm, ReportPing } from "./RateForm";
import { ReportContent } from "@/components/ReportContent";

/** One sentence for where the request stands, from the viewer's side. */
export function statusText(r: HelpRequest): string {
  const other = (r.role === "requester" ? r.helper_name : r.requester_name) ?? "the other person";
  if (r.role === "pinged") {
    return r.state === "dispatching" ? "Someone needs help with this now." : "This request has closed.";
  }
  if (r.state === "dispatching") return "Looking for a helper. You will be notified when someone accepts.";
  if (r.state === "unanswered") return "Nobody free picked this up.";
  if (r.state === "matched") return r.role === "requester" ? `${other} is ready to help you.` : `You are helping ${other}.`;
  if (r.state === "completed") return r.role === "requester" ? `Finished. ${other} helped you.` : `Finished. You helped ${other}.`;
  return "Closed.";
}

export function RequestCard({ request: r, onChanged, onAskAgain }: {
  request: HelpRequest;
  onChanged: () => void;
  onAskAgain?: (r: HelpRequest) => void;
}) {
  const [err, setErr] = useState<string | null>(null);
  const [sent, setSent] = useState(false);
  const run = async (fn: () => Promise<unknown>) => {
    setErr(null);
    try {
      await fn();
      onChanged();
    } catch (e) {
      setErr(message(e));
    }
  };
  const requester = r.role === "requester";
  const otherId = requester ? r.helper_id : r.requester_id;
  const otherName = requester ? r.helper_name : r.requester_name;
  const live = r.state === "matched" && r.role !== "pinged";
  return (
    <li className="card stack">
      <div>
        <strong>{r.instrument}</strong>
        <p style={{ margin: "4px 0" }}>{r.problem}</p>
        <p className="small muted">{statusText(r)}{r.created_at ? ` Asked ${formatDate(r.created_at)}.` : ""}</p>
        <div className="row small">
          {r.urgency === "high" && <span className="tag tag-accent">Urgent</span>}
          {requester && live && r.helper_rating !== null && <span className="tag">Rated {r.helper_rating} out of 5</span>}
          {live && r.recording_allowed && <span className="tag">Recording allowed by both</span>}
        </div>
      </div>

      {r.role === "pinged" && r.state === "dispatching" && (
        <div className="row">
          <CameraGate notices={r.notices} agreed={false} label="Help now" agreeLabel="Agree and join"
            onGo={async () => { await openCall(() => overmyshoulder.accept(r.id), r.id).finally(onChanged); }} />
          <button type="button" className="btn btn-sm" onClick={() => run(() => overmyshoulder.decline(r.id))}>Not me</button>
          <ReportPing id={r.id} />
        </div>
      )}

      {live && (
        <>
          <CameraGate notices={r.notices} agreed={r.my_camera_ack} label="Join the video call" agreeLabel="Agree and join"
            onGo={async () => {
              await openCall(async () => { if (!r.my_camera_ack) await overmyshoulder.agreeCamera(r.id); }, r.id);
              onChanged();
            }} />
          <p className="small muted">{requester ? "Use your rear camera to show the problem." : "They will show you the problem on their rear camera."}</p>
          <label className="check">
            <input type="checkbox" checked={r.my_recording_consent}
              onChange={(e) => run(() => overmyshoulder.recording(r.id, e.target.checked))} />
            <span>I agree to the session being recorded. Recording needs both of you, and starts the next time each of you joins.</span>
          </label>
          <div className="row">
            <button type="button" className="btn btn-sm" onClick={() => run(() => overmyshoulder.complete(r.id))}>Mark as done</button>
            {requester ? (
              <>
                <ConfirmButton label="They did not show up" question="Ask someone else instead?" yesLabel="Ask others" danger={false}
                  onConfirm={() => run(() => overmyshoulder.noShow(r.id))} />
                <ConfirmButton label="Cancel request" question="Cancel this request?" yesLabel="Cancel it"
                  onConfirm={() => run(() => overmyshoulder.cancel(r.id))} />
              </>
            ) : (
              <ConfirmButton label="I cannot help after all" question="Step back so others can be asked?" yesLabel="Step back"
                onConfirm={() => run(() => overmyshoulder.leave(r.id))} />
            )}
          </div>
        </>
      )}

      {requester && (r.state === "dispatching" || r.state === "unanswered") && (
        <div className="row">
          {!r.fallback?.secondopinion && !sent && (
            <WhenEnabled module="secondopinion">
              <ConfirmButton label="Ask for a written second opinion" danger={false} yesLabel="Send it"
                question="Send this problem, marked confidential, to a second opinion?"
                onConfirm={() => run(async () => { await overmyshoulder.secondOpinion(r.id); setSent(true); })} />
            </WhenEnabled>
          )}
          {r.state === "unanswered" && onAskAgain && (
            <button type="button" className="btn btn-sm" onClick={() => onAskAgain(r)}>Ask again</button>
          )}
          <ConfirmButton label="Cancel request" question="Cancel this request?" yesLabel="Cancel it"
            onConfirm={() => run(() => overmyshoulder.cancel(r.id))} />
        </div>
      )}
      {(sent || r.fallback?.secondopinion) && <p role="status" className="small">Sent to Second Opinion.</p>}

      {r.state === "completed" && r.role !== "pinged" && !r.rated && <RateForm request={r} onDone={onChanged} />}

      {r.role !== "pinged" && <div><ReportContent surface="overmyshoulder:request" id={r.id} what="this request" mine={requester} /></div>}
      {(live || r.state === "completed") && otherId && otherName && <BlockReport targetId={otherId} userId={otherId} name={otherName} />}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
    </li>
  );
}
