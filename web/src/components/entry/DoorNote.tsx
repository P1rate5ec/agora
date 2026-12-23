"use client";
/** Under the sign-in button, for someone without an account: is Agora open to new people, what to do with an invite, and
 * what happens with a group link they came from. Says nothing when anyone may join, or when the state is unknown. */
import Link from "next/link";
import { useEffect, useState } from "react";
import { admission, type DoorState } from "@/lib/api/admission";
import { savedInvite } from "@/lib/auth/invite";
import { useT } from "@/lib/i18n";

export function DoorNote({ groupLink }: { groupLink: boolean }) {
  const t = useT();
  const [state, setState] = useState<DoorState | null>(null);
  const [invited, setInvited] = useState(false);
  useEffect(() => {
    let on = true;
    admission.state().then((s) => { if (on) { setInvited(savedInvite() !== ""); setState(s); } }).catch(() => undefined);
    return () => { on = false; };
  }, []);
  if (!state || (state === "open" && !groupLink)) return null;
  return (
    <div className="card stack door-note" role="note">
      {groupLink && <p className="flush">{t(state === "open" ? "door.groupLinkOpen" : "door.groupLink")}</p>}
      {state !== "open" && (invited && state === "invite_only" ? <p className="flush">{t("door.inviteSaved")}</p> : (
        <>
          <p className="flush"><strong>{t(`door.${state}.title`)}</strong> {t("door.membersSignIn")}</p>
          <div className="row">
            {state === "invite_only" && <Link className="btn btn-sm" href="/invite">{t("door.haveInvite")}</Link>}
            <Link className="btn btn-sm" href="/#waitlist">{t("door.joinWaitlist")}</Link>
          </div>
        </>
      ))}
    </div>
  );
}
