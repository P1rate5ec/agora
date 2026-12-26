import { redirect } from "next/navigation";

/** /groups/<id> opens the group's page, which lives under Chats. */
export default async function GroupPage({ params }: { params: Promise<{ groupId: string }> }): Promise<never> {
  redirect(`/chats/${(await params).groupId}`);
}
