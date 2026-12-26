# Agora UI kit

Shared primitives for every screen. Import from `@/components/kit`. Styles: `src/styles/kit.css` (imported once by
the root layout); tokens: `src/app/globals.css` (`--radius-*`, `--space-*`, `--elev-*`, `--dur-*`, `--ease-*`, `--z-*`,
`--safe-*`, `--bar-top`, `--bar-bottom`). Live gallery in dev: `/kit-preview` (404 in production).
Every primitive keeps 44x44 targets, has an accessible name, works by keyboard and drops motion under reduced motion.

| Export | What it is | Example |
|---|---|---|
| `Skeleton` | Loading placeholder, announced once. Variants `line`, `avatar`, `row`, `post`, `card`, `field`. | `<Skeleton variant="post" count={3} />` |
| `SkeletonGroup`, `SkeletonShape` | Build a custom placeholder. | `<SkeletonGroup><SkeletonShape variant="avatar" width={56} height={56} /></SkeletonGroup>` |
| `BottomSheet` (`Dialog`) | Sheet from the bottom on phones, centred dialog above 680px. Focus trap, Escape, backdrop tap, drag-down, scroll lock, focus return, enter and exit motion (the last content stays while it leaves). | `<BottomSheet open={o} onClose={() => setO(false)} title="Connect" footer={<button className="btn btn-primary">Send</button>}>…</BottomSheet>` |
| `ActionSheet`, `ActionList`, `ActionItem`, `ActionNote` | Sheet/menu rows (52px, kanji, `danger`, `href` or `onClick`, `pressed`); `radio` list = single choice with a check mark. | `<ActionSheet open={o} onClose={c} title="This post"><ActionItem glyph="report" onClick={r}>Report</ActionItem></ActionSheet>` |
| `toast`, `useToast`, `dismissToast` | Snackbar from anywhere (the shell mounts `<Toaster/>`). Tones `info`/`success`/`warning`/`error`; one action; `onClose` runs once when it leaves for any reason but its action (send deferred calls then). | `toast("Saved")`, `toast.undo("Post hidden", restore)`, `toast({ message, action, onClose: commit })` |
| `Toaster`, `clearToasts` | The live region (already in AppShell); mount it yourself in tests, `clearToasts()` in `afterEach`. | `render(<Toaster />)` |
| `PullToRefresh` | Touch pull-down at the top of the page; spins until the promise settles. Keep a refresh button for mouse/keyboard. | `<PullToRefresh onRefresh={state.reload}>{list}</PullToRefresh>` |
| `useInfiniteScroll` | Callback ref for a sentinel after the last item; calls `onLoadMore` near the viewport. Keep a "Load more" button. | `const ref = useInfiniteScroll({ onLoadMore, hasMore, loading }); … <div ref={ref} />` |
| `Fab` | 56px floating action button, above the phone bottom nav and safe area. One per screen; `href` or `onClick`. | `<Fab label="Write a post" icon="write" onClick={openComposer} />` |
| `IconButton`, `IconLink` | Icon-only button/link, 44x44 min, `label` is the accessible name and tooltip. `icon` = glyph name, any other string (shown as text, e.g. "×") or node; `pressed`, `count`, `variant` (`ghost`/`outline`/`filled`). | `<IconButton label="Like" icon="star" count={37} pressed={liked} onClick={toggle} />` (name "Like", count read once as the description, state in `pressed`) |
| `Avatar`, `initialsOf` | The only avatar (S4). Member picture (`userId`), `src`, or initials; a skeleton until the picture is known or loaded, never initials then a photo. `kind`: `person` (circle), `group` (rounded square), `agent` (ring, "AI" when no initials); `shape="square"` is a deprecated alias of `kind="group"`. Sizes `xs` 24 / `sm` 32 / `md` 40 / `lg` 56 / `xl` 88; `ring`, `status`. | `<Avatar name={g.name} kind="group" size="sm" />` |
| `EmptyState` | Faint icon, title, text, up to 2 actions (first is primary). One per screen. `compact` is the quiet version for a section of a page: aligned left, no primary button, so several can share a screen. | `<EmptyState glyph="voice" title="Your feed is quiet" text="…" actions={[{ label: "Discover people", href: "/discover" }]} />` |
| `ErrorState` | `role="alert"` message + retry; after 3 retries links to support. | `<ErrorState message={state.error} onRetry={state.reload} />` |
| `Tabs`, `TabPanel` | ARIA tabs: arrows/Home/End, roving tabindex, sliding underline, scrolls sideways with edge fades and keeps the active tab in view; `sticky` marks the screen's primary tabs (`data-primary`) and pins them under the phone top bar; item `count` badge (`countTone: "neutral"` for plain totals). S2: primary tabs are the first thing under the top bar on phones; page actions go below them (`.kit-tabs-after`) or in an overflow. | `<Tabs base="feed" label="Feed" items={[{id:"following",label:"Following"}]} value={v} onChange={setV} sticky /><TabPanel base="feed" id={v}>…</TabPanel>` |
| `pop(el)` | One-shot "pop" on like/save, 240ms (no-op under reduced motion). | `onClick={() => { like(); pop(ref.current); }}` |
| `reveal(node)` | Skeleton to content: adds `.kit-reveal` (200ms opacity fade, nothing moves) to DOM elements or a fragment of them; component elements pass through. `Async` already does it when content replaces its skeleton (not for cached data). | `{loading ? <Skeleton variant="row" /> : reveal(<ul>…</ul>)}` |
| `canAnimate`, `EXIT_MS` | Exit motion gate: false under reduced motion or without the Web Animations API (jsdom), so unit tests see overlays leave at once. `EXIT_MS` = 180. | `if (canAnimate()) el.animate(frames, EXIT_MS)` |
| `PageFade`, `fadeIn(el)` | Page change (the shell already wraps every page): a View Transition of the page area only, 90 ms out and 160 ms in; the navigation stays still and clicks are never blocked. Browsers without it get a short fade; reduced motion gets neither. | — |
| `useReducedMotion`, `prefersReducedMotion` | Reduced motion: member choice (`<html data-motion>`) or device setting. | `const still = useReducedMotion();` |
| `useFocusTrap`, `useScrollLock`, `focusables` | Building blocks for custom overlays. | `useFocusTrap(ref, open, { onEscape: close })` |
| `useDragDismiss` | Finger-following drag that dismisses past a threshold (`down`/`left`/`right`, or `horizontal` both ways: `onDismiss(side)`, signed `offset`). | `const d = useDragDismiss({ direction: "horizontal", onDismiss: (side) => … })` |
| `useTopBarTitle`, `useTopBarBack` | Set the phone top-bar title / a ‹ back link (also shown left of the desktop top bar) while mounted. PageHeader calls both (`topBarTitle`, `back`). | `useTopBarBack({ href: "/questions", label: "Q&A" })` |
| `useTopBarAction` | One 44px icon action at the right of the phone top bar (in place of search) while mounted. Taken when it appears and when its `key` changes, not every render. PageHeader `topBarAction` / `topBarActionKey`. | `<PageHeader title="Edit profile" topBarAction={<IconButton label="Save" icon="done" onClick={save} />} />` |
| `Select` | Replaces every native `<select>` (S11). `role="combobox"` button + listbox: bottom sheet (52px rows) on phones, popover above 680px. Controlled `value`/`onChange(value)` or uncontrolled `defaultValue` + `name` (hidden input for FormData); starts on the first enabled option like a native select. `options=[{value,label,text?,disabled?}]`, `look="chip"` for a compact filter pill. Label it with `<label htmlFor={id}>` or `aria-label`. Tests: `chooseOption(combobox, value)` from `@/test/select`. | `<Select id="vis" value={v} onChange={setV} options={OPTS} />` |
| `TimeField` | Time of day as a Select (no native time input): `value`/`onChange` "HH:MM", `step` minutes (30). Labels via `formatHm` (9:30 PM / 21 h 30). | `<TimeField id="qh-from" value={from} onChange={setFrom} />` |
| `Switch`, `SwitchRow` | On/off that applies at once (settings): real `<input type=checkbox role=switch>` (`.kit-switch`). `SwitchRow{label, hint}` is the full-width row with the label and hint wired by id. Keep checkboxes for consent and multi-select. | `<SwitchRow label="Use quiet hours" hint="…" checked={on} onChange={(e) => set(e.target.checked)} />` |
| `SegmentedControl` | 2 to 4 exclusive choices shown at once; `role="radiogroup"`, arrow keys. `options=[{value,label,name?}]`, `label`, `size` `sm`/`md`. | `<SegmentedControl label="Theme" value={t} onChange={setT} options={THEMES} />` |
| `Chips`, `useEdgeFade` | Sentence-case filter chips (S2): `aria-pressed` buttons in a `role=group`, one row that scrolls sideways with edge fades. `items=[{id,label,count?,disabled?}]`, `value`, `onChange`, `label`, `trailing`. `useEdgeFade()` gives any scroller the same fades. | `<Chips label="Sort" items={SORTS} value={s} onChange={setS} />` |
| `Page`, `SectionHeading`, `CardTitle` | Layout (S3, S10). `Page{width: feed|form|wide, rail?}` when the route default is wrong. `SectionHeading{glyph?, as?, action?, id?}` = 11px uppercase label with kanji (`.kit-section-h`; `.gh` and `.section-h` headings look the same). `CardTitle{as?}` = the one sentence-case 20px title a card may have (`.kit-card-title`). | `<SectionHeading glyph="search" action={<Link href="/discover">See all</Link>}>Suggestions</SectionHeading>` |
| `StateTag`, `YourTurn`, `toneOf` | A state in a chip. The same tone for the same meaning on every screen: `turn` (purple: waits for the reader), `good`, `bad`, `warn`, `quiet` (everything else, also waiting for somebody else). `StatusTag` in `components/ui.tsx` picks the tone from the API's status word. Never use `tag-accent` for a state. | `{mine && <YourTurn />}` `<StateTag tone="good">Passed</StateTag>` |
| `NowBox` | "What happens now" at the top of a detail page: who has to act and the one button for it. `tone`: `turn`, `good`, `wait`. | `<NowBox tone="turn" title="Your turn: accept or decline"><button className="btn btn-primary">Accept</button></NowBox>` |
| `RouteSkeleton` | Route-shaped loading placeholder (posts, rows, cards, fields, profile head) chosen from the pathname; every `loading.tsx` and the shell boot use it (S17). | `export default function Loading() { return <RouteSkeleton />; }` |

CSS helpers (no component): `.press` (scale on `:active`; `.btn`, `.kit-icon-btn`, `a.card`, nav items already have it),
`.press-row` (a wash on `:active`, no scale, for full-width rows; ActionItem, settings rows, connections, saved people,
Q&A cards, search and help rows already have it; pressing a button inside a row presses only the button),
`.kit-fade-in` (CSS page enter), `.kit-reveal` (what `reveal()` adds), `.kit-pop` (what `pop()` adds), `.kit-decor`
(decorative motion the "subtle" tier drops).

## Motion (M-pass 2026-12-13)

150-250ms, transform and opacity only, all of it off under reduced motion (device setting or Settings > Accessibility).
Enter: sheet 250ms slide up (dialog: fade + 8px lift), toast 250ms rise, page 90ms out + 160ms in (`.page-swap` in kit.css), skeleton to content 200ms fade.
Exit: sheet and dialog 180ms (slide down on phones, fade on desktop) and toast 180ms fade down; the leaving copy is inert
and `aria-hidden`, focus and page scroll come back when the exit starts, and a replaced toast crossfades with the new
one. Press: `.press` scale or `.press-row` wash. Tabs: the underline slides (250ms). Like/save: `pop()` + colour.

Full-screen editors (`isEditorRoute` in `lib/layout.ts`: /profile/edit, /profile/avatar, /questions/ask, new community)
hide the bottom nav below 700px (`.shell[data-editor]`); give them a PageHeader `back`.

Page header on phones: `PageHeader` hides its big title and lead at <= 860px (the title moves to the top bar). Pass
`topBarTitle` for a shorter bar title, `showTitleOnPhone` / `showSubtitleOnPhone` to keep them visible.

## Design rules (design review 2026-12-12, phase A)

- **S1 header**: `PageHeader{title, subtitle?, actions?, back?, topBarTitle?}`. No breadcrumb or eyebrow; H1 at most 36px;
  content starts by y=180 at 1280. `back={{ href, label }}` replaces in-page "← Back" links.
- **S7 empty**: always kit `EmptyState`; titles in sentence case; shared strings `common.empty.*` (`title`, `caughtUp`,
  `noResults`, `noResultsText`, `filtered`, `filteredText`, `seeAll`, `endOfList`), `common.error.load`, `common.retry`.
- **S9 links**: links are not underlined by default; inline links in running text (`p`, `dd`, `.prose`, `.lead`, `.notice`,
  `.alert`, `.hint`) are. Names (`strong > a`, `.mrow-name > a`, `.q-author`) and card titles are bold, no underline.
  The accessibility "underline links" setting still underlines every link.
- **S10 width**: `lib/layout.ts widthFor(pathname)` sets `.content[data-width]`: `feed` 640, `rail` 640 + 300 rail,
  `form` 720, `wide` 1100. Tablets (700-860px) get an 80px icon rail and a centred 640 column.
- **S12 focus**: one 2px `--focus` outline, offset 2px; on fields the border takes the colour, no second ring.
- **S14 hover**: every `:hover` rule sits inside `@media (hover: hover)`.
- **S15 dates**: `formatDate` ("now", "12m", "3h", "6d", then "Dec 5" / "Dec 5, 2025"), `formatDay`, `formatAbsolute`,
  `formatClock`, `formatNumber`, `formatHm` from `@/lib/format`; `<When at day? prefix?/>` renders `<time>` with the
  absolute time in `title`. No `toLocale*String()` or ISO dates in member text.
- **S16 labels**: one label per destination (`nav.*` keys): Home, Discover, Requests, Q&A, Chats, Alerts, Profile,
  Reputation, Settings, Help (fr: Accueil, Découvrir, Demandes, Q&R, Messages, Alertes, Profil, Réputation,
  Paramètres, Aide). Page titles use the same words.
- **Narrow helpers**: `.kit-narrow-hide` / `.kit-narrow-only` (<= 860px, where the phone top bar shows) pick between a
  desktop header action and its copy under the tabs (`.kit-tabs-after`).

## Toasts (M2, M3, N4)

One toast at a time: a new one replaces the current one. While a sheet or dialog is open the toast moves above the
sheet's top edge (`data-over-sheet="above"`, `--toast-bottom`) or, if there is no room, to the top of the screen
(`"top"`). Surface: `--bg-3` (a raised dark tone in Dusk, not a light card), `--line-2` border, action in `--primary`.

## Mock QA switch

Mock mode only (`NEXT_PUBLIC_API_MOCK=1`): add `?mockState=error`, `slow` or `empty` to any URL to see every screen's
ErrorState, Skeleton (3 s) or EmptyState; `?mockState=off` clears it. Kept per tab in sessionStorage; the shell's own
requests are exempt. See `src/lib/api/mock/qaState.ts`.

## Checks

`e2e/consistency.mock.mjs` (run by `scripts/ci_local.sh e2e-mock`) fails a launch-core route at 390 or 1280 on: a native
`<select>` / `<input type=time>`; member text with an ISO date or week, an enum key (`foo.bar`), `humans_only` or
"mock" (except the MOCK DATA tag; "e.g." and e-mail/URL words are allowed); primary tabs more than 24px below the phone
top bar; a photo avatar beside an initials tile; content starting below y=180 at 1280.
`src/lib/__tests__/glyphs.test.tsx` keeps one kanji per meaning across nav, actions and settings sections.
