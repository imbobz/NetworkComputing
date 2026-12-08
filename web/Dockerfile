# syntax=docker/dockerfile:1
# Build context: repository root (npm workspace + its lockfile live there).

# ---------------------------------------------------------------- build ---
FROM node:26.14.0-alpine3.25 AS build
WORKDIR /src

COPY package.json package-lock.json ./
COPY web/application/package.json web/application/
RUN --mount=type=cache,target=/root/.npm \
    npm ci --workspace web/application --no-audit --no-fund

COPY web/application web/application
RUN npm run web:build

# -------------------------------------------------------------- runtime ---
FROM caddy:2.11.9-alpine AS runtime

COPY web/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /src/web/application/dist /srv

EXPOSE 80 443 443/udp

HEALTHCHECK --interval=15s --timeout=3s --retries=3 \
    CMD ["wget", "-qO", "/dev/null", "http://127.0.0.1:2019/config/"]
