/**
 * Finds details in a text that could show who wrote it or who it is about: names, places of work, contact details,
 * exact dates, references. Runs only in the browser, before anything is sent, and stores nothing. It is a helper, not a
 * guarantee: it cannot see that "the only woman in a two-person lab" identifies someone, and the screens say so.
 */
export type FlagKind = "name" | "institution" | "contact" | "date" | "reference" | "place";
export interface Flag { kind: FlagKind; text: string; start: number; end: number }

export const FLAG_LABEL: Record<FlagKind, string> = {
  name: "looks like a name", institution: "looks like a place of work", contact: "contact detail or link",
  date: "exact date", reference: "paper, grant or title that can be looked up", place: "looks like a place",
};
/** What a flagged detail is replaced with. */
export const NEUTRAL: Record<FlagKind, string> = {
  name: "someone", institution: "my institution", contact: "(removed)", date: "recently", reference: "a paper", place: "another place",
};

const W = "[\\p{Lu}][\\p{L}'’\\-]+";
const ORG = "(?:University|Universit[éàyä]t?|Universidad|Université|Institute|Institut|College|School|Hospital|Academy|Laborator(?:y|ies)|Laboratoire|Department|Centre|Center|Faculty|Foundation|Clinic)";
const MONTH = "(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)";
// Most telling first: a stretch of text is reported once, by the first rule that covers it.
const RULES: [FlagKind, RegExp][] = [
  ["contact", /[\p{L}\d._%+-]+@[\p{L}\d.-]+\.\p{L}{2,}/gu],
  ["reference", /\b(?:https?:\/\/)?(?:doi\.org\/)?10\.\d{4,9}\/\S+/giu],
  ["contact", /\b\d{4}-\d{4}-\d{4}-\d{3}[\dXx]\b/gu],
  ["contact", /\bhttps?:\/\/\S+|\bwww\.\S+|\b[a-z\d-]+(?:\.[a-z\d-]+)*\.(?:edu|org|com|net|ac\.[a-z]{2}|gov|ca|de|fr|uk|io)\b\S*/giu],
  ["contact", /(?<![\p{L}\d])@[\p{L}\d_.]{3,}/gu],
  ["date", /\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}[/.]\d{1,2}[/.]\d{2,4}\b/gu],
  ["contact", /(?<!\d)\+?\d[\d\s().-]{7,}\d(?!\d)/gu],
  ["reference", /\barXiv:?\s?\d{4}\.\d{4,5}\b|\b(?:grant|award|project|patent|thesis)\s+(?:no\.?|number|#)?\s*[A-Z\d][A-Z\d/-]*\d[A-Z\d/-]*/giu],
  ["reference", /[“"][^”"\n]{12,}[”"]/gu],
  ["institution", new RegExp(`(?:${W}\\s+){0,3}${ORG}(?:\\s+(?:of|for|de|der|für)(?:\\s+(?:the|la))?(?:\\s+${W}){1,3})?`, "gu")],
  ["institution", new RegExp(`${W}(?:\\s+${W})?\\s+[Ll]ab\\b`, "gu")],
  ["institution", /(?<![\p{L}\d])[A-Z]{3,6}(?![\p{L}\d])/gu],
  ["name", new RegExp(`\\b(?:Dr|Prof|Professor|Doctor|Mr|Mrs|Ms|Mx|Sir)\\.?\\s+${W}(?:\\s+${W}){0,2}`, "gu")],
  ["date", new RegExp(`\\b\\d{1,2}(?:st|nd|rd|th)?\\s+(?:of\\s+)?${MONTH}(?:,?\\s+\\d{4})?\\b|\\b${MONTH}\\s+\\d{1,2}(?:st|nd|rd|th)?(?:,?\\s+\\d{4})?\\b`, "gu")],
  ["name", new RegExp(`(?<![\\p{L}])${W}(?:\\s+${W}){1,2}`, "gu")],
  ["place", new RegExp(`(?<=\\b(?:in|at|from|near|to)\\s)${W}`, "gu")],
  ["name", new RegExp(`(?<=\\b(?:supervisor|adviser|advisor|boss|professor|postdoc|colleague|student|mentor|collaborator|called|named|with|by),?\\s)${W}`, "giu")],
];
const NOT_NAMES = new Set(["I", "The", "My", "He", "She", "They", "We", "It", "This", "That", "When", "After", "Before", "But", "And", "If", "In", "On", "At", "For",
  "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December", "Monday", "Tuesday", "Wednesday",
  "Thursday", "Friday", "Saturday", "Sunday", "English", "French", "German", "Chinese", "Agora", "Outside", "Ear", "PhD", "Phd", "Then", "Now", "Since", "Because", "Our", "His", "Her",
  "Their", "What", "How", "Should", "Can", "Is", "Do", "Last", "Also", "However", "Yesterday", "Today", "Christmas", "Python", "Zoom"]);
/** Capital letters that name nobody. */
const COMMON = new Set("PI PIS MSC BSC HR AI DNA RNA PCR US USA UK EU OK CV IRB FAQ PDF MRI TA RA ECR ORCID".split(" "));
const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** `known`: names the browser already has (the writer's own, the people they want kept out). Each word of two or more
 * letters counts, in any case. */
export function findIdentifying(text: string, known: string[] = []): Flag[] {
  const out: Flag[] = [];
  const free = (start: number, end: number) => out.every((f) => end <= f.start || start >= f.end);
  const add = (kind: FlagKind, start: number, raw: string) => {
    const t = raw.replace(/[\s.,;:!?)\]]+$/u, "");
    if (t && free(start, start + t.length)) out.push({ kind, text: t, start, end: start + t.length });
  };
  const words = [...new Set(known.flatMap((k) => k.split(/[\s,@]+/)).map((x) => x.trim().replace(/^[.]+|[.]+$/g, ""))
    .filter((x) => x.length > 1 && !/^(dr|prof|professor|mr|mrs|ms|the|of|and|university)$/i.test(x)))];
  const run = (kind: FlagKind, re: RegExp, asIs = false) => {
    for (const m of text.matchAll(re)) {
      let start = m.index, raw = m[0];
      if (!asIs && (kind === "name" || kind === "place" || kind === "institution")) {  // drop an ordinary word that only starts a sentence ("The Lab", "My Postdoc")
        for (;;) {
          const first = /^(\S+)\s*/u.exec(raw);
          if (!first || !NOT_NAMES.has(first[1]!)) break;
          start += first[0].length;
          raw = raw.slice(first[0].length);
        }
        if (!raw || !/^\p{Lu}/u.test(raw) || COMMON.has(raw.toUpperCase())) continue;
        // One word left of a longer match, at the start of a sentence, is most often just a sentence.
        if (raw !== m[0] && !/\s/.test(raw) && kind === "name" && !/^\p{Lu}\p{L}+$/u.test(raw)) continue;
      }
      add(kind, start, raw);
    }
  };
  for (const [kind, re] of RULES.slice(0, 2)) run(kind, re);
  if (words.length) run("name", new RegExp(`(?<![\\p{L}\\d])(?:${words.map(esc).join("|")})(?![\\p{L}\\d])`, "giu"), true);
  for (const [kind, re] of RULES.slice(2)) run(kind, re);
  return out.sort((a, b) => a.start - b.start);
}

/** The text with one flagged stretch replaced by a neutral word. */
export function neutralise(text: string, f: Flag): string {
  return text.slice(f.start, f.end) === f.text ? text.slice(0, f.start) + NEUTRAL[f.kind] + text.slice(f.end) : text;
}
