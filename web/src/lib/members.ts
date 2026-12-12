/**
 * Batched, cached lookups for things shown next to a member's name: their avatar and their rank badge (flair).
 * A screen with 40 posts asks once per kind, not 40 times: ids requested in the same tick are fetched together
 * (up to 100 per request) and kept for a few minutes. `forgetMember` drops one member (after they change avatar).
 */
"use client";
import { useEffect, useState } from "react";
import { avatars, type PublicAvatar } from "@/lib/api/avatars";
import { reputation, type Flair } from "@/lib/api/reputation";

const TTL_MS = 5 * 60_000;

function batcher<T>(fetchMany: (ids: string[]) => Promise<Record<string, T | null>>) {
  const cache = new Map<string, { at: number; value: T | null }>();
  const waiting = new Map<string, ((v: T | null) => void)[]>();
  const listeners = new Set<() => void>();
  let timer: ReturnType<typeof setTimeout> | null = null;

  function flush() {
    timer = null;
    const ids = [...waiting.keys()];
    const calls = new Map(waiting);
    waiting.clear();
    for (let i = 0; i < ids.length; i += 100) {
      const chunk = ids.slice(i, i + 100);
      fetchMany(chunk).then((items) => {
        for (const id of chunk) {
          const value = items[id] ?? null;
          cache.set(id, { at: Date.now(), value });
          for (const cb of calls.get(id) ?? []) cb(value);
        }
      }).catch(() => {
        for (const id of chunk) for (const cb of calls.get(id) ?? []) cb(null);  // badges are decoration: fail quietly
      });
    }
  }

  return {
    peek(id: string): T | null | undefined {
      const hit = cache.get(id);
      return hit && Date.now() - hit.at < TTL_MS ? hit.value : undefined;
    },
    get(id: string): Promise<T | null> {
      const known = this.peek(id);
      if (known !== undefined) return Promise.resolve(known);
      return new Promise((resolve) => {
        waiting.set(id, [...(waiting.get(id) ?? []), resolve]);
        timer ??= setTimeout(flush, 10);
      });
    },
    forget(id: string) {
      cache.delete(id);
      for (const l of listeners) l();
    },
    subscribe(l: () => void) {
      listeners.add(l);
      return () => { listeners.delete(l); };
    },
  };
}

const avatarBatch = batcher<PublicAvatar>(async (ids) => (await avatars.batch(ids)).items);
const flairBatch = batcher<Flair>(async (ids) => (await reputation.flair(ids)).items);

function useBatched<T>(b: ReturnType<typeof batcher<T>>, id: string | null | undefined): T | null {
  const [got, setGot] = useState<{ id: string; value: T | null } | null>(null);
  const [gen, setGen] = useState(0);
  useEffect(() => b.subscribe(() => setGen((g) => g + 1)), [b]);
  useEffect(() => {
    if (!id) return;
    let live = true;
    void b.get(id).then((value) => { if (live) setGot({ id, value }); });
    return () => { live = false; };
  }, [b, id, gen]);
  if (!id) return null;
  return got?.id === id ? got.value : b.peek(id) ?? null;
}

/** Like useBatched, but `undefined` while the answer is not known yet (so callers can show a skeleton, not initials). */
function useBatchedState<T>(b: ReturnType<typeof batcher<T>>, id: string | null | undefined): T | null | undefined {
  const [got, setGot] = useState<{ id: string; value: T | null } | null>(null);
  const [gen, setGen] = useState(0);
  useEffect(() => b.subscribe(() => setGen((g) => g + 1)), [b]);
  useEffect(() => {
    if (!id) return;
    let live = true;
    void b.get(id).then((value) => { if (live) setGot({ id, value }); });
    return () => { live = false; };
  }, [b, id, gen]);
  if (!id) return null;
  return got?.id === id ? got.value : b.peek(id);
}

/** The member's avatar as the signed-in viewer may see it, or null while loading / when hidden. */
export function useMemberAvatar(userId: string | null | undefined): PublicAvatar | null {
  return useBatched(avatarBatch, userId);
}

/** The member's avatar: `undefined` while loading, `null` when hidden or none, else the avatar. */
export function useMemberAvatarState(userId: string | null | undefined): PublicAvatar | null | undefined {
  return useBatchedState(avatarBatch, userId);
}

/** The member's rank badge, or null when they hide it (or while it loads). */
export function useFlair(userId: string | null | undefined): Flair | null {
  return useBatched(flairBatch, userId);
}

/** After the member changes their own avatar or rank visibility, show the new one at once. */
export function forgetMember(userId: string): void {
  avatarBatch.forget(userId);
  flairBatch.forget(userId);
}

const photoUrls = new Map<string, Promise<string | null>>();
/** An object URL for a member picture (the route needs the Agora token, so it is fetched, not linked). */
export function usePhotoUrl(url: string | null | undefined): string | null {
  return usePhotoUrlState(url) ?? null;
}
/** Like usePhotoUrl, but `undefined` while the picture is still being fetched. */
export function usePhotoUrlState(url: string | null | undefined): string | null | undefined {
  const [got, setGot] = useState<{ url: string; src: string | null } | null>(null);
  useEffect(() => {
    if (!url) return;
    let live = true;
    if (!photoUrls.has(url)) {
      photoUrls.set(url, avatars.photoBlob(url).then((b) => URL.createObjectURL(b)).catch(() => { photoUrls.delete(url); return null; }));
    }
    void photoUrls.get(url)!.then((src) => { if (live) setGot({ url, src }); });
    return () => { live = false; };
  }, [url]);
  if (!url) return null;
  return got?.url === url ? got.src : undefined;
}
