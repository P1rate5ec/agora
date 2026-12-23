# Agora web app. Listens on :3000. NEXT_PUBLIC_* values are read at request time (see src/lib/config.ts),
# so the same image works for any domain.
# Node is pinned to web/.nvmrc (audit Kimi H9: the locked test/build toolchain needs ^22.22.2 || ^24.15.0).
# The base image is pinned by digest, like services/Dockerfile. To move it: `docker buildx imagetools inspect
# node:<version>-alpine`, replace the tag and the digest in NODE_IMAGE below (scripts/ci_local.sh compose checks the pin).
ARG NODE_IMAGE=node:22.23.5-alpine@sha256:4e5e4d771c83a7427bf92fa7706b43a3bb0e0374ff2583319a4af2e46e05e694
FROM ${NODE_IMAGE} AS deps
WORKDIR /app
COPY package.json package-lock.json .npmrc .nvmrc ./
COPY scripts/check-node.mjs ./scripts/
RUN node scripts/check-node.mjs && npm ci

FROM ${NODE_IMAGE} AS build
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM ${NODE_IMAGE}
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000
COPY --from=build /app/package.json /app/package-lock.json ./
COPY --from=build /app/node_modules ./node_modules
COPY --from=build /app/.next ./.next
COPY --from=build /app/public ./public
USER node
EXPOSE 3000
CMD ["npx", "next", "start", "-p", "3000"]
