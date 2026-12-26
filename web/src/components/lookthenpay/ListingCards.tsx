"use client";
import Link from "next/link";
import { YourTurn } from "@/components/kit";
import type { Listing, Purchase } from "@/lib/api/lookthenpay";
import { StatusTag } from "@/components/ui";
import { money, Person, fileSize, usePersonName } from "@/components/deals/parts";
import { KIND_WORDS, statusOf, yourTurn } from "./words";

export function ListingCard({ l, own = false }: { l: Listing; own?: boolean }) {
  return (
    <article className="card deal-card">
      <div className="spread">
        <h2><Link href={`/look-then-pay/${encodeURIComponent(l.id)}`}>{l.title}</Link></h2>
        <span className="deal-price">{money(l.price_minor, l.currency)}</span>
      </div>
      {l.descriptor.description && <p className="clamp">{l.descriptor.description}</p>}
      <div className="row small muted">
        <span className="tag">{KIND_WORDS[l.descriptor.kind ?? "dataset"] ?? "File"}</span>
        <span>{l.assertions.length} checkable claim{l.assertions.length === 1 ? "" : "s"}</span>
        {l.descriptor.file_size ? <span>{fileSize(l.descriptor.file_size)}</span> : null}
        {own ? l.state === "withdrawn" && <StatusTag status="withdrawn" label="Not listed" /> : <Person id={l.seller_id} />}
      </div>
    </article>
  );
}

export function PurchaseCard({ p }: { p: Purchase }) {
  const other = usePersonName(p.role === "buyer" ? p.seller_id : p.buyer_id);
  return (
    <article className="card deal-card">
      <div className="spread">
        <h2><Link href={`/look-then-pay/purchases/${encodeURIComponent(p.id)}`}>{p.title}</Link></h2>
        <span className="deal-price">{money(p.price_minor, p.currency)}</span>
      </div>
      <div className="row small">
        {yourTurn(p) && <YourTurn />}
        <span className="tag tag-status">{statusOf(p)}</span>
        <span className="muted">{p.role === "buyer" ? "From" : "To"} {other}</span>
      </div>
    </article>
  );
}
