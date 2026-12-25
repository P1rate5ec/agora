"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { EmptyState, Skeleton } from "@/components/kit";
import { placeUrl } from "@/lib/chatLinks";
import { currentScheme, frameBlocked, onSchemeChange, readFrameMessage, setFrameBlocked, tellFrame, type ToFrame } from "@/lib/chatFrame";

/** loading → shown, or one of the states the member can act on. */
type View = "loading" | "starting" | "signin" | "shown" | "signin-needed" | "other-account" | "failed";

/** No sign of life from the frame, a chat that started but never finished, or a sign-in that never came back: stop
 * waiting and offer the new tab. */
export const FRAME_WAIT_MS = 30_000;
export const START_WAIT_MS = 90_000;
export const SIGNIN_WAIT_MS = 25_000;
/** The frame finished loading something, but it was not a chat page (a refusal has no script to say hello). */
export const SILENT_WAIT_MS = 4_000;

const SCREENS: Record<"signin-needed" | "other-account" | "failed", { title: string; text: string; glyph: "protect" | "person" | "talk" }> = {
  "signin-needed": { glyph: "protect", title: "Sign in to your chats",
    text: "Your chats need you to sign in once more. Open them in a new tab, sign in there, then come back and try again." },
  "other-account": { glyph: "person", title: "Chats are signed in as someone else",
    text: "This browser still has another member's chats open. Open chats in a new tab, sign out there, then try again here." },
  failed: { glyph: "talk", title: "Chats could not open here",
    text: "Your browser did not show this conversation inside Agora. It still opens in a new tab." },
};

/**
 * An open conversation: the chat web app in a frame, driven by messages (lib/chatFrame.ts). The first `place` is loaded
 * by address; later ones move the same frame, so switching conversations does not reload it. `userId` is the member's
 * own chat id: when this browser is signed in to chat as somebody else, that conversation is never shown; the frame is
 * asked once to sign that account out and sign in again. The frame may run scripts and forms and open new tabs, but it
 * cannot move the Agora page itself.
 */
export function ChatFrame({ place, title, userId, onPlace, onOpen }: {
  place: string; title: string; userId: string; onPlace: (place: string) => void; onOpen: (path: string) => void;
}) {
  const [attempt, setAttempt] = useState(0);
  const [view, setView] = useState<View>("loading");
  const [src, setSrc] = useState<string | null>(null);
  const frame = useRef<HTMLIFrameElement>(null);
  const now = useRef({ place, at: place, userId, onPlace, onOpen, loaded: place, switched: false, heard: false });
  const tell = useCallback((m: ToFrame) => tellFrame(frame.current?.contentWindow, m), []);

  useEffect(() => {
    const n = now.current;
    n.userId = userId; n.onPlace = onPlace; n.onOpen = onOpen;
  });

  // Start (again): the address of the conversation open right now, unless this tab already learned it cannot work.
  useEffect(() => {
    const n = now.current;
    n.heard = false;
    n.switched = false;
    n.at = n.place;
    n.loaded = n.place;
    const blocked = frameBlocked();
    // eslint-disable-next-line react-hooks/set-state-in-effect -- reads browser storage, only known after mount
    setView(blocked ? "failed" : "loading");
    setSrc(blocked ? null : placeUrl(n.place));
  }, [attempt]);

  // Another conversation was picked in Agora.
  useEffect(() => {
    const n = now.current;
    n.place = place;
    if (n.at === place) return;
    n.at = place;
    tell({ type: "go", place });
  }, [place, tell]);

  useEffect(() => {
    if (view !== "loading" && view !== "starting" && view !== "signin") return;
    const t = window.setTimeout(() => {
      if (view === "loading") setFrameBlocked(true); // it never said anything; a slow start is not a refusal
      setView(view === "signin" ? "signin-needed" : "failed");
    }, { loading: FRAME_WAIT_MS, starting: START_WAIT_MS, signin: SIGNIN_WAIT_MS }[view]);
    return () => window.clearTimeout(t);
  }, [view, attempt]);

  useEffect(() => {
    const onMessage = (e: MessageEvent) => {
      const m = readFrameMessage(e, frame.current?.contentWindow);
      if (!m) return;
      const n = now.current;
      n.heard = true;
      if (m.type === "open") return n.onOpen(m.path);
      if (m.type === "at") {
        if (m.place === n.at) return;
        n.at = m.place;
        n.place = m.place;
        return n.onPlace(m.place);
      }
      if (m.state === "loading") {
        setView((v) => (v === "loading" || v === "signin" ? "starting" : v));
        return tell({ type: "hello", scheme: currentScheme(), tidy: true });
      }
      if (m.state === "signin") return setView("signin");
      if (m.state === "signin-needed") return setView("signin-needed");
      if (m.state === "page") return setView("shown");
      if (m.user !== n.userId) {
        if (m.user === null || n.switched) return setView("other-account");
        n.switched = true;
        setView("signin");
        return tell({ type: "switch" });
      }
      setView("shown");
      // Picked while the frame was still starting.
      if (n.loaded !== n.place) {
        n.loaded = n.place;
        tell({ type: "go", place: n.place });
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [tell]);

  useEffect(() => onSchemeChange((scheme) => tell({ type: "theme", scheme })), [tell]);

  const silent = useRef(0);
  useEffect(() => () => window.clearTimeout(silent.current), [attempt]);
  function onLoad() {
    window.clearTimeout(silent.current);
    if (now.current.heard) return;
    silent.current = window.setTimeout(() => {
      if (now.current.heard) return;
      setFrameBlocked(true);
      setView("failed");
    }, SILENT_WAIT_MS);
  }

  const problem = view === "signin-needed" || view === "other-account" || view === "failed" ? SCREENS[view] : null;
  const waiting = view === "loading" || view === "starting" || view === "signin";
  return (
    <div className="cframe" data-view={view} aria-busy={waiting}>
      {waiting && (
        <div className="cframe-over">
          <p className="small muted" role="status">{view === "signin" ? "Signing you in to your chats…" : "Opening your chats…"}</p>
          <div aria-hidden="true"><Skeleton variant="row" count={5} /></div>
        </div>
      )}
      {problem && (
        <div className="cframe-over" role="alert">
          <EmptyState glyph={problem.glyph} title={problem.title} text={problem.text} actions={[
            { label: "Open in a new tab", onClick: () => { window.open(placeUrl(now.current.place), "_blank", "noreferrer"); } },
            { label: "Try again here", onClick: () => { setFrameBlocked(false); setAttempt((n) => n + 1); } },
          ]} />
        </div>
      )}
      {src && !problem && (
        <iframe key={attempt} id="chat-frame" ref={frame} src={src} title={title} onLoad={onLoad}
          className="cframe-frame" tabIndex={waiting ? -1 : 0} aria-hidden={waiting || undefined}
          sandbox="allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox allow-downloads allow-modals"
          allow="clipboard-write; fullscreen" />
      )}
    </div>
  );
}
