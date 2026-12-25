"use client";
import { useEffect } from "react";
import { PublicPage } from "@/components/help/PublicPage";
import { NotFoundBody } from "@/components/NotFoundBody";
import { ErrorState, Skeleton } from "@/components/kit";
import { publicCheck } from "@/lib/api/humanhand";
import { useApi } from "@/lib/useApi";
import { VerifyPanel } from "./VerifyPanel";

/** "Check a record" for anyone, signed in or not. The server decides whether it exists: only when Human Hand Records are
 * released to everyone. Otherwise this address looks like any other that does not exist. */
export function PublicCheck() {
  const state = useApi(() => publicCheck.available(), []);
  useEffect(() => { if (state.data) document.title = "Check a record · Agora"; }, [state.data]);
  if (state.error) return <PublicPage label="Agora"><ErrorState message={state.error} onRetry={state.reload} /></PublicPage>;
  if (state.data === undefined) return <PublicPage label="Agora"><Skeleton variant="card" count={1} label="Loading" /></PublicPage>;
  if (!state.data) return <NotFoundBody />;
  return (
    <PublicPage label="Human Hand Record">
      <h1>Check a record</h1>
      <p className="lead">Someone gave you a Human Hand Record file? See whether it is unchanged since Agora sealed it. You need no account.</p>
      <VerifyPanel lookup={publicCheck.lookup} />
    </PublicPage>
  );
}
