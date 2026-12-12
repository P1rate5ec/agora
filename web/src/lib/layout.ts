/**
 * Content width per route (design rule S10). The app shell puts the result on `.content[data-width]`:
 *   feed  640px column (lists, feeds, threads, people);      rail  640px column + 300px side rail (Home, Q&A list);
 *   form  720px (editors, forms; Settings uses `rail` for its section list + 720px form);                   wide  1100px (galleries, tools, staff consoles).
 * Screens that need something else wrap their content in the kit <Page width rail>.
 */
export type ContentWidth = "feed" | "rail" | "form" | "wide";

const RULES: [RegExp, ContentWidth][] = [
  [/^\/home$/, "rail"],
  [/^\/questions$/, "rail"],
  [/^\/settings(\/|$)/, "rail"],
  [/^\/(account-status|connect-ai)(\/|$)/, "form"],
  [/^\/questions\/(ask|communities\/new)$/, "form"],
  [/^\/profile\/avatar$/, "wide"],
  [/^\/(home|discover|requests|chats|notifications|search|profile|questions|join)(\/|$)/, "feed"],
];

export function widthFor(pathname: string): ContentWidth {
  for (const [re, w] of RULES) if (re.test(pathname)) return w;
  return "wide";
}
