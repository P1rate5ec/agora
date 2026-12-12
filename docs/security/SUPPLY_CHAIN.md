# Supply chain

## CI (`.github/workflows/ci.yml`, `.github/dependabot.yml`)
- Top-level `permissions: contents: read`.
- Jobs: `pip-audit` (services), `npm audit --omit=dev --audit-level=high` (web), `gitleaks` (CLI 8.21.2, checksum verified, full history), `trivy config` on `infra/`, `sbom` (anchore/sbom-action, SPDX JSON, uploaded as artifact `sbom`).
- Dependabot: pip (`/services`), npm (`/web`), docker (`/services`, `/infra`), github-actions (`/`), weekly.
- **Action SHA pinning: NOT DONE.** `gh api` was refused in the session that wrote this (no GitHub access), so no commit SHAs could be resolved and none were invented. Actions are still tag-referenced. Run `infra/scripts/pin-actions.sh` with a logged-in `gh`: it rewrites each `uses: o/r@tag` to `o/r@<40-hex sha> # tag`, dereferencing annotated tags (tested here against a stub `gh`). Dependabot then keeps the SHAs fresh.
- Unverified: none of the new jobs has run (no runner here). `trivy-action@0.28.0` and the gitleaks version are from memory: confirm on first run.

## Container images
Pinned `name:tag@sha256:...` in `infra/docker-compose.yml`, resolved 2026-12-06 (Docker Hub registry API and ghcr.io token endpoint, `Docker-Content-Digest` of the index/manifest list): pgvector/pgvector:pg16, redis:7-alpine, redis:alpine, postgres:16-alpine, zulip/zulip-postgresql:14, memcached:alpine, rabbitmq:4.2, nginx:1-alpine, caddy:2, ghcr.io zulip-server 12.6-0 (re-resolved 2026-12-12 by `docker pull`, index digest), mastodon v4.7.3 and mastodon-streaming v4.7.3, jitsi web/prosody/jicofo/jvb stable-11509-2.
Floating tags (`memcached:alpine`, `redis:alpine`, `caddy:2`, `nginx:1-alpine`) are frozen by their digest; Dependabot's docker ecosystem proposes digest bumps.

**TODO (unresolvable here, quay.io blocked by the proxy):** `quay.io/keycloak/keycloak:26.8.2`, `quay.io/minio/minio:RELEASE.2025-09-07T16-13-09Z`. Resolve with `docker buildx imagetools inspect <ref>` and append `@sha256:...`. MinIO's community distribution status also needs a decision. `build:` images (`services/Dockerfile`, `web`) have base images to pin in their own Dockerfiles (outside this lane; check `FROM` lines).

## Release signing and provenance (design, not implemented)
1. Build in CI on tag push only; the build job alone gets `id-token: write` and `packages: write`.
2. Push images to a registry by digest. Sign with **cosign keyless** (GitHub OIDC identity), `cosign sign <image>@sha256:...`.
3. Attach SLSA provenance via `slsa-framework/slsa-github-generator` (container generator, level 3) and the SBOM from the `sbom` job as a cosign attestation (`cosign attest --type spdxjson`).
4. **Verify before deploy:** the deploy script refuses any image whose digest lacks (a) a cosign signature from the expected workflow identity (`--certificate-identity` and `--certificate-oidc-issuer` pinned) and (b) a provenance attestation (`cosign verify-attestation --type slsaprovenance`). Compose files reference digests only, so what was verified is exactly what runs.
5. Dependency integrity: lockfiles committed; `pip install --require-hashes` for the image build (pip-compile `--generate-hashes`) and `npm ci`.
6. Keys: no long-lived signing key if keyless works; otherwise a hardware-backed key held by a human, never in CI secrets or in the API environment (see CREDENTIALS.md).
