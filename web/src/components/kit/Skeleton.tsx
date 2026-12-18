"use client";
import { Children, Fragment, cloneElement, isValidElement, type CSSProperties, type ReactElement, type ReactNode } from "react";

/** Skeleton to content: adds `.kit-reveal` (a 200ms opacity fade-in, nothing moves; off under reduced motion) to the
 * content that replaces a placeholder. Works on DOM elements and on a fragment of DOM elements; a component element is
 * returned as it is (give its root `className="kit-reveal"` yourself if it should fade). `Async` does this for you. */
export function reveal(node: ReactNode): ReactNode {
  if (!isValidElement(node)) return node;
  if (node.type === Fragment) {
    const kids = (node as ReactElement<{ children?: ReactNode }>).props.children;
    return <>{Children.map(kids, (k) => reveal(k))}</>;
  }
  if (typeof node.type !== "string") return node;
  const el = node as ReactElement<{ className?: string }>;
  return cloneElement(el, { className: el.props.className ? `${el.props.className} kit-reveal` : "kit-reveal" });
}

export type SkeletonVariant = "line" | "avatar" | "card" | "post" | "row" | "field";
const WIDTHS = ["92%", "78%", "64%", "86%", "54%"];

/** One placeholder shape. Decorative (aria-hidden): wrap shapes in <SkeletonGroup> (or use <Skeleton variant="card"|
 * "post"|"row"> which already announce themselves) so screen readers hear "Loading" once. */
export function SkeletonShape({ variant = "line", width, height, className }: {
  variant?: "line" | "avatar" | "block"; width?: string | number; height?: string | number; className?: string;
}) {
  const style: CSSProperties = {};
  if (width !== undefined) style.width = width;
  if (height !== undefined) style.height = height;
  return <span aria-hidden="true" className={`kit-sk kit-sk-${variant} kit-decor${className ? ` ${className}` : ""}`} style={style} />;
}

/** A busy region announced once ("Loading"), holding any placeholder shapes. */
export function SkeletonGroup({ label = "Loading", children, className }: { label?: string; children: React.ReactNode; className?: string }) {
  return (
    <div role="status" aria-busy="true" aria-label={label} className={`kit-sk-group${className ? ` ${className}` : ""}`}>
      {children}
    </div>
  );
}

/** Loading placeholder (redesign 5.2). Variants: `line` (text lines), `avatar` (circle), `row` (avatar + 2 lines: chats,
 * notifications, people), `post` (feed post: avatar, 2 lines, action bar), `card` (title + lines in a card frame),
 * `field` (settings: label + input). `count` repeats the shape; `lines` sets the text lines. Static under reduced motion. */
export function Skeleton({ variant = "line", count = 1, lines, label = "Loading", size = 40 }: {
  variant?: SkeletonVariant; count?: number; lines?: number; label?: string; size?: number;
}) {
  const n = Math.max(1, count);
  const items = Array.from({ length: n }, (_, i) => <SkeletonItem key={i} variant={variant} lines={lines} size={size} i={i} />);
  return <SkeletonGroup label={label} className={`kit-sk-${variant}s`}>{items}</SkeletonGroup>;
}

function Lines({ n, offset = 0 }: { n: number; offset?: number }) {
  return <>{Array.from({ length: n }, (_, j) => <SkeletonShape key={j} width={WIDTHS[(j + offset) % WIDTHS.length]} />)}</>;
}

function SkeletonItem({ variant, lines, size, i }: { variant: SkeletonVariant; lines?: number; size: number; i: number }) {
  switch (variant) {
    case "avatar":
      return <SkeletonShape variant="avatar" width={size} height={size} />;
    case "row":
      return (
        <div className="kit-sk-row">
          <SkeletonShape variant="avatar" width={size} height={size} />
          <div className="kit-sk-lines"><SkeletonShape width="42%" /><Lines n={lines ?? 1} offset={i} /></div>
        </div>
      );
    case "post":
      return (
        <div className="kit-sk-card kit-sk-post">
          <div className="kit-sk-row">
            <SkeletonShape variant="avatar" width={size} height={size} />
            <div className="kit-sk-lines"><SkeletonShape width="38%" /><SkeletonShape width="22%" /></div>
          </div>
          <div className="kit-sk-lines"><Lines n={lines ?? 2} offset={i + 1} /></div>
          <div className="kit-sk-acts">{[0, 1, 2, 3].map((k) => <SkeletonShape key={k} width={44} />)}</div>
        </div>
      );
    case "card":
      return (
        <div className="kit-sk-card">
          <SkeletonShape width="48%" height={16} />
          <div className="kit-sk-lines"><Lines n={lines ?? 3} offset={i} /></div>
        </div>
      );
    case "field":
      return (
        <div className="kit-sk-field">
          <SkeletonShape width="28%" height={10} />
          <SkeletonShape variant="block" height={44} />
        </div>
      );
    default:
      return <div className="kit-sk-lines"><Lines n={lines ?? 3} offset={i} /></div>;
  }
}
