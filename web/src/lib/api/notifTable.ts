// What is known about a kind of notification, from the one table the services declare (notifKinds.generated.ts).
import { safeAppPath } from "../auth/returnTo";
import { KIND_TABLE, PAGE_FEATURES, type KindRow } from "./notifKinds.generated";

export { CATEGORIES, KIND_TABLE } from "./notifKinds.generated";
export type { KindRow } from "./notifKinds.generated";

export interface KindInfo extends KindRow { module: string }

function row(module: string, kind: string): KindInfo {
  const { prefix: _p, kinds, ...base } = KIND_TABLE[module]!;
  return { ...base, ...kinds[kind], module };
}

/** The kind's own row, else its feature's, else null (a kind this version does not know). */
export function kindInfo(kind: string): KindInfo | null {
  for (const [module, m] of Object.entries(KIND_TABLE)) if (Object.hasOwn(m.kinds, kind)) return row(module, kind);
  let best: string | null = null;
  for (const [module, m] of Object.entries(KIND_TABLE)) {
    if (m.prefix && kind.startsWith(m.prefix) && (best === null || m.prefix.length > KIND_TABLE[best]!.prefix.length)) best = module;
  }
  return best === null ? null : row(best, kind);
}

/** The feature an address needs, undefined for the pages that are always there. */
export const pageFeature = (path: string): string | undefined => PAGE_FEATURES[path.slice(1).split(/[/?#]/)[0]!];

function filled(template: string, data: Record<string, unknown>): string | null {
  let whole = true;
  const out = template.replace(/\{(\w+)\}/g, (_, k: string) => {
    const v = data[k];
    if ((typeof v === "string" && v) || typeof v === "number") return encodeURIComponent(v);
    whole = false;
    return "";
  });
  return whole ? out : null;
}

/** Where a notification leads, worked out here: only for an API that does not say (`link`). Same rule as kinds.link in
 * the services: the sender's own same-site link, else the first address whose ids are all there. */
export function tableLink(kind: string, data: Record<string, unknown>): string | null {
  const own = safeAppPath(typeof data.link === "string" ? data.link : null);
  if (own) return own;
  for (const to of kindInfo(kind)?.to ?? []) {
    const path = filled(to, data);
    if (path) return path;
  }
  return null;
}

export interface SwitchInfo { key: string; module: string; category: string; icon: string; private: boolean }

/** Every switch of the notification settings, in the order of the table. */
export function switches(): SwitchInfo[] {
  const out = new Map<string, SwitchInfo>();
  const add = (r: KindInfo) => {
    if (r.switch && !out.has(r.switch)) out.set(r.switch, { key: r.switch, module: r.module, category: r.category, icon: r.icon, private: !!r.private });
  };
  for (const [module, m] of Object.entries(KIND_TABLE)) {
    const { prefix: _p, kinds: _k, ...base } = m;
    if (m.prefix) add({ ...base, module });
    for (const kind of Object.keys(m.kinds)) add(row(module, kind));
  }
  return [...out.values()];
}
