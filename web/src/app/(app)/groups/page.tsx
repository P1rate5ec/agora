import { redirect } from "next/navigation";

/** /groups: people type and share it; the list of groups to join lives at /groups/explore. */
export default function GroupsPage(): never {
  redirect("/groups/explore");
}
