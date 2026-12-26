"use client";
import { makingof, type PrivateItem } from "@/lib/api/makingof";
import { useApi } from "@/lib/useApi";
import { useFeatures } from "@/lib/useFeatures";
import { isEnabled } from "@/lib/release";
import { Async } from "@/components/ui";
import { useAction } from "@/components/story/useAction";
import { ActionStatus } from "@/components/story/ActionStatus";

/** The member's own private items, each offered to this group's stories only if ticked. */
export function PrivateEvidence({ groupId }: { groupId: string }) {
  const state = useApi(async () => {
    const [items, optins] = await Promise.all([makingof.privateItems(), makingof.optins()]);
    return { items, on: optins.filter((o) => o.group_id === groupId).map((o) => `${o.item_kind}:${o.item_id}`) };
  }, [groupId]);
  const action = useAction();
  const vault = isEnabled(useFeatures().data, "vault");
  const toggle = (item: PrivateItem, on: boolean) => action.run(async () => {
    const row = { group_id: groupId, item_kind: item.kind, item_id: item.id };
    await (on ? makingof.optIn(row) : makingof.optOut(row));
    state.reload();
  }, on ? "This group's stories may now mention it." : "Removed from this group's stories.");

  return (
    <details>
      <summary>Your private items ({vault ? "dead ends, vault entries" : "dead ends"})</summary>
      <div className="stack" style={{ marginTop: 8 }}>
        <p className="small muted">Only what you tick can appear in this group&rsquo;s stories. Unticking removes it again, and takes down a published story that used it.</p>
        <ActionStatus error={action.error} done={action.done} />
        <Async state={state} skeleton="row">
          {({ items, on }) => items.length === 0 ? <p className="small muted">{vault ? "You have no dead ends or vault entries." : "You have no dead ends."}</p> : (
            <ul className="stack plain">
              {items.map((i) => {
                const key = `${i.kind}:${i.id}`;
                return (
                  <li key={key}>
                    <label className="check"><input type="checkbox" checked={on.includes(key)} disabled={action.busy} onChange={(e) => toggle(i, e.target.checked)} /> <span style={{ overflowWrap: "anywhere" }}>{i.label}</span></label>
                  </li>
                );
              })}
            </ul>
          )}
        </Async>
      </div>
    </details>
  );
}
