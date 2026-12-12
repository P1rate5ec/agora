# Known release blockers

Read by `GET /v1/admin/release` (`known_blockers`: every line starting with "- "). Keep one blocker per bullet.
This repository is public: name the gate, never the weakness. Details live in the private operations repository
(docs/PRIVATE_DOCS.md). Remove a bullet only with evidence named in the commit. Wording rules: docs/RELEASE.md.

- Alpha gate: live evidence on the private test server for every launch-core service, an independent penetration test, and the privacy lawyer's review of the Terms and Privacy policy.
- Phase 1 exit gate: the Postgres concurrency and failure-injection suites pass repeatedly in CI.
- Phase 2 exit gate: the measurable UI gates (viewports, touch targets, keyboard and screen-reader review) are verified.
- Payment activation gate: money modules stay off until legal, provider and security sign-off.
