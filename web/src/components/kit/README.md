# Agora UI kit

Shared primitives for every screen. Import from `@/components/kit`. Styles: `src/styles/kit.css` (imported once by
the root layout); tokens: `src/app/globals.css` (`--radius-*`, `--space-*`, `--elev-*`, `--dur-*`, `--ease-*`, `--z-*`,
`--safe-*`, `--bar-top`, `--bar-bottom`). Live gallery in dev: `/kit-preview` (404 in production).
Every primitive keeps 44x44 targets, has an accessible name, works by keyboard and drops motion under reduced motion.

| Export | What it is | Example |
|---|---|---|
| `Skeleton` | Loading placeholder, announced once. Variants `line`, `avatar`, `row`, `post`, `card`, `field`. | `<Skeleton variant="post" count={3} />` |
| `SkeletonGroup`, `SkeletonShape` | Build a custom placeholder. | `<SkeletonGroup><SkeletonShape variant="avatar" width={56} height={56} /></SkeletonGroup>` |
| `BottomSheet` (`Dialog`) | Sheet from the bottom on phones, centred dialog above 680px. Focus trap, Escape, backdrop tap, drag-down, scroll lock, focus return. | `<BottomSheet open={o} onClose={() => setO(false)} title="Connect" footer={<button className="btn btn-primary">Send</button>}>…</BottomSheet>` |
| `ActionSheet`, `ActionList`, `ActionItem`, `ActionNote` | Sheet/menu rows (52px, kanji, `danger`, `href` or `onClick`, `pressed`); `radio` list = single choice with a check mark. | `<ActionSheet open={o} onClose={c} title="This post"><ActionItem glyph="report" onClick={r}>Report</ActionItem></ActionSheet>` |
| `toast`, `useToast`, `dismissToast` | Snackbar from anywhere (the shell mounts `<Toaster/>`). Tones `info`/`success`/`warning`/`error`; one action; `onClose` runs once when it leaves for any reason but its action (send deferred calls then). | `toast("Saved")`, `toast.undo("Post hidden", restore)`, `toast({ message, action, onClose: commit })` |
| `Toaster`, `clearToasts` | The live region (already in AppShell); mount it yourself in tests, `clearToasts()` in `afterEach`. | `render(<Toaster />)` |
| `PullToRefresh` | Touch pull-down at the top of the page; spins until the promise settles. Keep a refresh button for mouse/keyboard. | `<PullToRefresh onRefresh={state.reload}>{list}</PullToRefresh>` |
| `useInfiniteScroll` | Callback ref for a sentinel after the last item; calls `onLoadMore` near the viewport. Keep a "Load more" button. | `const ref = useInfiniteScroll({ onLoadMore, hasMore, loading }); … <div ref={ref} />` |
| `Fab` | 56px floating action button, above the phone bottom nav and safe area. One per screen; `href` or `onClick`. | `<Fab label="Write a post" icon="write" onClick={openComposer} />` |
| `IconButton`, `IconLink` | Icon-only button/link, 44x44 min, `label` is the accessible name and tooltip. `icon` = glyph name, any other string (shown as text, e.g. "×") or node; `pressed`, `count`, `variant` (`ghost`/`outline`/`filled`). | `<IconButton label="Like, 37" icon="star" count={37} pressed={liked} onClick={toggle} />` |
| `Avatar`, `initialsOf` | Circular avatar: member picture (`userId`), `src`, or initials. Sizes `xs` 24 / `sm` 32 / `md` 40 / `lg` 56 / `xl` 88; `shape="square"` (rounded tile, groups); `ring` (sunset ring), `status`. | `<Avatar name={p.display_name} userId={p.user_id} size="lg" ring />` |
| `EmptyState` | Faint kanji, title, text, up to 2 actions (first is primary). | `<EmptyState glyph="voice" title="Your feed is quiet" text="…" actions={[{ label: "Discover people", href: "/discover" }]} />` |
| `ErrorState` | `role="alert"` message + retry; after 3 retries links to support. | `<ErrorState message={state.error} onRetry={state.reload} />` |
| `Tabs`, `TabPanel` | ARIA tabs: arrows/Home/End, roving tabindex, sliding underline, scrolls sideways; `sticky` pins under the phone top bar; item `count` badge (`countTone: "neutral"` for plain totals). | `<Tabs base="feed" label="Feed" items={[{id:"following",label:"Following"}]} value={v} onChange={setV} sticky /><TabPanel base="feed" id={v}>…</TabPanel>` |
| `pop(el)` | One-shot "pop" on like/save (no-op under reduced motion). | `onClick={() => { like(); pop(ref.current); }}` |
| `PageFade`, `fadeIn(el)` | Route fade + 8px lift (the shell already wraps every page). | — |
| `useReducedMotion`, `prefersReducedMotion` | Reduced motion: member choice (`<html data-motion>`) or device setting. | `const still = useReducedMotion();` |
| `useFocusTrap`, `useScrollLock`, `focusables` | Building blocks for custom overlays. | `useFocusTrap(ref, open, { onEscape: close })` |
| `useDragDismiss` | Finger-following drag that dismisses past a threshold (`down`/`left`/`right`, or `horizontal` both ways: `onDismiss(side)`, signed `offset`). | `const d = useDragDismiss({ direction: "horizontal", onDismiss: (side) => … })` |
| `useTopBarTitle` | Sets the phone top-bar title while mounted (PageHeader calls it for you). | `useTopBarTitle(question.title)` |

CSS helpers (no component): `.press` (scale on `:active`; `.btn`, `.kit-icon-btn`, `a.card`, nav items already have it),
`.kit-fade-in` (CSS page enter), `.kit-pop` (what `pop()` adds), `.kit-decor` (decorative motion the "subtle" tier drops).

Page header on phones: `PageHeader` hides its section rule, big title and lead at <= 860px (the title moves to the top
bar). Pass `topBarTitle` for a shorter bar title, `showTitleOnPhone` / `showSubtitleOnPhone` to keep them visible.
