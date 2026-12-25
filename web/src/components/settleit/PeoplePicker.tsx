"use client";
import { useState } from "react";
import { account, groups, requests } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Select } from "@/components/kit/Select";

/** People the member already knows (connections and group members), by name. Sends the user id; nobody types one. */
export function PeoplePicker({ id, value, onChange }: { id: string; value: string; onChange: (id: string) => void }) {
  const state = useApi(async () => {
    const [me, links, mine] = await Promise.all([account.me(), requests.connections().catch(() => []), groups.mine().catch(() => [])]);
    const names = new Map<string, string>(links.map((c) => [String(c.user_id), c.display_name]));
    const lists = await Promise.all(mine.slice(0, 20).map((g) => groups.members(String(g.id)).catch(() => [])));
    for (const m of lists.flat()) {
      const u = m as { user_id: string; display_name?: string; is_agent?: boolean };
      if (!u.is_agent && u.display_name) names.set(String(u.user_id), u.display_name);
    }
    names.delete(String(me.user_id));
    return [...names].sort((a, b) => a[1].localeCompare(b[1]));
  }, []);
  const people = state.data ?? [];
  const [touched, setTouched] = useState(false);
  return (
    <>
      <Select id={id} value={value} onChange={(v) => { setTouched(true); onChange(v); }}
        options={[{ value: "", label: state.loading ? "Loading…" : people.length ? "Choose a person" : "Nobody yet", disabled: true },
          ...people.map(([v, label]) => ({ value: v, label }))]} />
      {!state.loading && !people.length && !touched && (
        <span className="hint">You can invite a connection or someone in one of your groups. Find people under Discover.</span>
      )}
    </>
  );
}
