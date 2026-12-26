/** Secure messages kept in this browser, seen from the account settings: is there anything, and delete it. */
import { account } from "@/lib/api";
import { readHeader, Vault } from "./vault";
import { forgetOldRecord, oldRecord } from "./localStore";

/** The Agora user id whose secure messages are in this browser (locked), or null. */
export async function localOwner(): Promise<string | null> {
  const { user_id } = await account.me();
  return (await readHeader(user_id).then(Boolean, () => true)) || oldRecord(user_id) ? user_id : null;
}
export async function forgetLocal(userId: string): Promise<void> {
  forgetOldRecord(userId);
  await Vault.erase(userId);
}
