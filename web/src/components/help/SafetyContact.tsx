"use client";
import Link from "next/link";
import { moderation } from "@/lib/api/moderation";
import { useApi } from "@/lib/useApi";

/** How to reach the people who handle safety reports: the operator's address when one is set, and always the contact
 * page, so a missing address (or an API that does not answer) never leaves a dead end. */
export function SafetyContact() {
  const policy = useApi(() => moderation.policy());
  const email = policy.data?.contact_email;
  return (
    <section className="card stack" aria-labelledby="safety-contact-h">
      <h2 id="safety-contact-h">Reach the safety team</h2>
      <p>
        Write to us from the <Link href="/contact">contact page</Link>
        {email && <> or at <a href={`mailto:${email}`} style={{ overflowWrap: "anywhere" }}>{email}</a></>}. If someone is in danger now, call your local emergency number first.
      </p>
    </section>
  );
}
