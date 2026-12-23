"use client";
import { useEffect, useRef, useState } from "react";
import { takeSignoutNotice, type SignoutNotice } from "@/lib/auth/signoutNotice";

/** On the sign-in page, right after "Sign out everywhere": what ended, and every part that did not end yet. Takes
 * focus so a screen reader reads it after the page change. Renders nothing otherwise. */
export function SignoutResult() {
  const [notice, setNotice] = useState<SignoutNotice | null>(null);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const n = takeSignoutNotice(); // read once: a second run finds nothing and must not clear it
    if (n) queueMicrotask(() => setNotice(n));
  }, []);
  useEffect(() => {
    if (notice) box.current?.focus();
  }, [notice]);
  if (!notice) return null;
  const open = notice.stillOpen;
  return (
    <div ref={box} role="status" tabIndex={-1} className={`alert${open.length ? " alert-warning" : ""}`}>
      <p className="flush">{notice.message}</p>
      {open.length > 0 && <ul aria-label="Not signed out yet">{open.map((x) => <li key={x}>{x}</li>)}</ul>}
    </div>
  );
}
