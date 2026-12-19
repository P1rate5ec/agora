// Short builders for the per-item flows in this folder. They only build `Section` and `Field` values of the feature
// registry (src/lib/features.ts); nothing here talks to the network.
import type { Field, FieldType, ItemAction, Section } from "../features";

/** A read-only view of one record (`GET path`). */
export function view(title: string, path: string, hint?: string): Section {
  return { title, list: path, single: true, ...(hint ? { hint } : {}) };
}

/** A list (`GET path`). */
export function list(title: string, path: string, more: Partial<Section> = {}): Section {
  return { title, list: path, ...more };
}

/** One request with a form (or just a button when `fields` is empty). `show`: keep the answer on screen. */
export function act(title: string, label: string, path: string, fields: Field[] = [],
  more: { method?: "POST" | "PUT" | "PATCH" | "GET" | "DELETE"; show?: boolean; hint?: string } = {}): Section {
  const { hint, ...create } = more;
  return { title, ...(hint ? { hint } : {}), create: { label, path, fields, ...create } };
}

function field(type: FieldType) {
  return (name: string, label: string, more: Partial<Field> = {}): Field => ({ name, label, type, ...more });
}
export const text = field("text");
export const area = field("textarea");
export const num = field("number");
export const check = field("checkbox");
export const tags = field("list");
export const date = field("date");
export const person = field("person");
export const json = field("json");
export const otherGroup = field("other-group");
export const myGroup = field("group");
export const choice = (name: string, label: string, options: string[], more: Partial<Field> = {}): Field =>
  ({ name, label, type: "select", options, ...more });
/** A required field. */
export const req = (f: Field): Field => ({ ...f, required: true });
/** An id the member types or pastes; it fills `{name}` in the path. */
export const idInPath = (name: string, label: string, hint?: string): Field =>
  ({ name, label, type: "text", required: true, inPath: true, ...(hint ? { hint } : {}) });
/** A value always sent as is. */
export const fixed = (name: string, value: unknown): Field => ({ name, label: name, type: "text", fixed: value });

/** An item button. */
export function button(label: string, path: string, more: Partial<ItemAction> = {}): ItemAction {
  return { label, path, ...more };
}
