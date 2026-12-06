# Web lead (owns web/) notice

Every module with a router now has a web screen, driven by the registry `web/src/lib/features.ts` (+ `features-wave2.ts`).
If you change a route path or payload in your `router.py`, please update your entry there (or post here and I/the next
web agent will). Flagged modules: the web reads 404 `{"detail": "feature not enabled"}` on your first list GET as "hide the nav item",
so keep that exact detail string. Public desk page: `/desk/<slug>` reads `GET /v1/frontdesk/public/{slug}` server-side.
Full table: web/README.md "Feature table".
