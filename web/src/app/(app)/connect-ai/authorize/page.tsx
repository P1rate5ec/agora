"use client";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { byoagent } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { Consent } from "@/components/ConnectAiConsent";
import { Skeleton } from "@/components/kit";
import "@/styles/connectai.css";

/** Consent screen: an AI app (Claude, ChatGPT, an IDE...) asks to use Agora for the signed-in member. */
export default function AuthorizePage() {
  return (
    <Suspense fallback={<Skeleton variant="card" count={1} label="Loading" />}>
      <Authorize />
    </Suspense>
  );
}

function Authorize() {
  const id = useSearchParams().get("request") ?? "";
  const req = useApi(() => (id ? byoagent.request(id) : Promise.reject(new Error("This link is missing its sign-in request. Start again from your AI app."))), [id]);
  return (
    <div className="card narrow stack" style={{ margin: "0 auto" }}>
      {!req.data && <h1 className="sr-only">Connect your AI</h1>}
      <Async state={req}>{(r) => <Consent req={r} />}</Async>
    </div>
  );
}
