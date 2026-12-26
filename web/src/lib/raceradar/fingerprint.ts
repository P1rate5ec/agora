// The browser side of services/agora/modules/raceradar/client.py: draft text stays on this device; only SHA-256
// hashes of its distinct words and neighbouring word pairs are sent. Must stay identical to the Python (tested).
const TOKEN = /[a-z0-9][a-z0-9\-+]*/g;
const STOP = new Set(("a an and are as at be by for from has have i in is it its of on or that the this to was we with our my " +
  "using use used study studies research work working").split(" "));

export function words(text: string): string[] {
  return (text.toLowerCase().match(TOKEN) ?? []).filter((t) => t.length >= 3 && !STOP.has(t));
}

async function sha(value: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

/** The distinct words and word pairs of the parts (title, abstract, each keyword); pairs never span two parts. */
export function features(parts: string[]): { words: string[]; pairs: string[] } {
  const w = new Set<string>();
  const p = new Set<string>();
  for (const part of parts) {
    const list = words(part);
    list.forEach((t) => w.add(t));
    for (let i = 1; i < list.length; i++) p.add(`${list[i - 1]} ${list[i]}`);
  }
  return { words: [...w], pairs: [...p] };
}

export async function fingerprint(parts: string[]): Promise<{ keyword_hashes: string[]; phrase_hashes: string[] }> {
  const f = features(parts);
  const hash = (values: string[], prefix: string) => Promise.all(values.map((v) => sha(prefix + v))).then((h) => h.sort());
  return { keyword_hashes: await hash(f.words, "raceradar:"), phrase_hashes: await hash(f.pairs, "raceradar:2:") };
}
