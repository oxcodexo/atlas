# syntax=docker/dockerfile:1.7

# Build Caddy with the rate-limit handler used by the public login and
# Control UI routes. The base images are pinned by digest and version.
FROM caddy:2.11.9-builder-alpine@sha256:9b3b78b3c3217d80a9c3b1ed0bef225f88a08b13b6ab49d2acb9c25236ce2d8b AS builder

RUN xcaddy build v2.11.9 \
    --with github.com/mholt/caddy-ratelimit@v0.1.0

FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0

COPY --from=builder /usr/bin/caddy /usr/bin/caddy
RUN setcap cap_net_bind_service=+p /usr/bin/caddy \
    && caddy version \
    && caddy list-modules | grep -q '^http.handlers.rate_limit$'
