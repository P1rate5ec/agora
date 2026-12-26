/**
 * Content width per route (design rule S10). The app shell puts the result on `.content[data-width]`:
 *   feed  640px column (lists, feeds, threads, people);      rail  640px column + 300px side rail (Home, Q&A list);
 *   form  720px (editors, forms; Settings uses `rail` for its section list + 720px form);                   wide  1100px (galleries, tools, staff consoles).
 *   tool  720px of text that starts at the same left edge as `wide`, so the title stays put from one tool to the next.
 * Screens that need something else wrap their content in the kit <Page width rail>.
 */
export type ContentWidth = "feed" | "rail" | "form" | "tool" | "wide";

const RULES: [RegExp, ContentWidth][] = [
  [/^\/home$/, "rail"],
  [/^\/questions$/, "rail"],
  [/^\/settings(\/|$)/, "rail"],
  [/^\/chats\/open$/, "wide"],
  [/^\/account-status(\/|$)/, "form"],
  [/^\/(connect-ai|front-desk|cold-read|payments)(\/|$)/, "tool"],
  [/^\/questions\/(ask|communities\/new)$/, "form"],
  [/^\/(missing-piece|opportunities|replicate|pilot-match)(\/|$)/, "tool"],
  [/^\/anomaly-drawer(\/|$)/, "tool"],
  [/^\/profile\/avatar$/, "wide"],
  [/^\/(home|discover|requests|chats|notifications|search|profile|questions|join)(\/|$)/, "feed"],
];

export function widthFor(pathname: string): ContentWidth {
  for (const [re, w] of RULES) if (re.test(pathname)) return w;
  return "wide";
}

/** Full-screen editors and the open conversation: on phones (< 700px) the shell hides the bottom nav there (`.shell[data-editor]`), so the form
 * and the keyboard get the room; the top bar's ‹ back (PageHeader `back`, which each of these sets) is the way out. */
const EDITORS = [/^\/chats\/open$/, /^\/profile\/(edit|avatar)$/, /^\/questions\/(ask|communities\/new)$/, /^\/anomaly-drawer\/(new|[^/]+\/edit)$/];
export function isEditorRoute(pathname: string): boolean {
  return EDITORS.some((re) => re.test(pathname));
}

/** Screens that fill the window and scroll inside themselves (an open conversation): `.shell[data-fill]`. */
export function isFillRoute(pathname: string): boolean {
  return /^\/chats\/open$/.test(pathname);
}
