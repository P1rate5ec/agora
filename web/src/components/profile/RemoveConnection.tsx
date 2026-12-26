"use client";
import { useState } from "react";
import { requests } from "@/lib/api";
import { invalidate } from "@/lib/queryCache";
import { ConfirmButton } from "../Confirm";
import { toast } from "../kit";

/** Ends a connection (the same words as the phone app). Shown behind "More" on a connection's profile. */
export function RemoveConnection({ userId, name, onDone }: { userId: string; name: string; onDone: () => void }) {
  const [err, setErr] = useState<string | null>(null);
  async function remove() {
    setErr(null);
    try {
      await requests.disconnect(userId);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not remove the connection. Try again.");
      return;
    }
    invalidate(["requests"]);
    invalidate(["profile", userId]);
    toast({ message: `${name} is no longer a connection.`, tone: "success" });
    onDone();
  }
  return (
    <div className="stack">
      <div><ConfirmButton label="Remove connection" yesLabel="Remove"
        question={`Remove ${name} from your connections? They are not told. Your profile fields for connections are hidden from them again, and you would need a new request to connect.`}
        onConfirm={remove} /></div>
      {err && <p role="alert" className="small alert alert-error">{err}</p>}
    </div>
  );
}
