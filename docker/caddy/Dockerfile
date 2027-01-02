# syntax=docker/dockerfile:1.7

# Official Caddy base image pinned by digest. The custom binary below adds the
# github.com/mholt/caddy-ratelimit v0.1.0 module used by the public login,
# OAuth, Control UI, and 9Router rate limits in docker/caddy/sites.caddy.
#
# Download Caddy's official prebuilt custom binary instead of compiling Caddy
# and its Go dependencies with xcaddy on every fresh build. This keeps the
# edge image build to a single verified ~51 MB download with no Go build cache.
FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0

ARG TARGETARCH
ARG TARGETVARIANT

# The caddyserver.com download API builds Caddy 2.11.9 plus the pinned
# rate-limit plugin version. Pin the SHA-256 of each platform artifact so the
# image is deterministic: if upstream rebuilds the artifact or moves to a newer
# Caddy, the build fails closed until the version and checksums are reviewed
# and updated together. Verify the version and module list at build time.
RUN set -eu; \
    url=''; sha256=''; \
    case "${TARGETARCH}" in \
        amd64) \
            url='https://caddyserver.com/api/download?os=linux&arch=amd64&p=github.com/mholt/caddy-ratelimit@v0.1.0'; \
            sha256='b2fa96a01129c5bcb46ed6ec465c16c8c4473bb7ff54c2ff1d48115ab271505c' ;; \
        arm64) \
            url='https://caddyserver.com/api/download?os=linux&arch=arm64&p=github.com/mholt/caddy-ratelimit@v0.1.0'; \
            sha256='71997c3ef4492d49edfe413937433549dfa4e8b27b33c5f9fd9cc6c85706c95c' ;; \
        arm) \
            case "${TARGETVARIANT}" in \
                v7|7) \
                    url='https://caddyserver.com/api/download?os=linux&arch=arm&arm=7&p=github.com/mholt/caddy-ratelimit@v0.1.0'; \
                    sha256='a86961d2fd8628617fe599654e5ffb9b380ed61efa32bb0ce169ccaeb250bc48' ;; \
                *) echo "unsupported arm variant: ${TARGETVARIANT}" >&2; exit 1 ;; \
            esac ;; \
        *) echo "unsupported architecture: ${TARGETARCH}" >&2; exit 1 ;; \
    esac; \
    curl --fail --location --retry 5 --retry-delay 2 --retry-all-errors --silent --show-error --output /tmp/caddy "${url}"; \
    printf '%s  %s\n' "${sha256}" /tmp/caddy | sha256sum -c -; \
    install -m 0755 /tmp/caddy /usr/bin/caddy; \
    rm -f /tmp/caddy; \
    setcap cap_net_bind_service=+p /usr/bin/caddy; \
    test "$(caddy version | cut -d' ' -f1)" = 'v2.11.9'; \
    caddy version; \
    caddy list-modules | grep -q '^http.handlers.rate_limit$'
