"""How OAuth clients describe themselves: redirect URIs, metadata, and fetching.

Dynamic registration and Client ID Metadata Documents share one validator. The
document fetcher is reachable by unauthenticated callers, so it only connects to
addresses it has checked to be public and never follows redirects.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import socket
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

MAX_REDIRECT_URIS = 10
MAX_URI_LENGTH = 2048
MAX_NAME_LENGTH = 120
MAX_CLIENT_ID_URL_LENGTH = 512
MAX_DOCUMENT_BYTES = 10 * 1024
FETCH_TIMEOUT_SECONDS = 5.0
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
GRANT_TYPES = ("authorization_code", "refresh_token")
# NAT64 (and DNS64 answers) carry an IPv4 address in the low 32 bits.
NAT64_PREFIX = ipaddress.IPv6Network("64:ff9b::/96")
# Other ranges that embed an IPv4 address and so can reach private hosts.
TRANSLATION_NETWORKS = tuple(
    ipaddress.ip_network(net) for net in ("64:ff9b:1::/48", "2001::/32", "2002::/16")
)


class OAuthError(Exception):
    def __init__(self, error: str, description: str, status_code: int = 400) -> None:
        super().__init__(description)
        self.error = error
        self.description = description
        self.status_code = status_code


@dataclass(frozen=True)
class ClientMetadata:
    name: str
    redirect_uris: list[str]
    grant_types: list[str]
    auth_method: str


def check_redirect_uri(uri: object) -> str:
    error = OAuthError(
        "invalid_redirect_uri",
        "Redirect URIs must be https (or loopback http) without a fragment or wildcard.",
    )
    if not isinstance(uri, str) or len(uri) > MAX_URI_LENGTH or not uri.isprintable():
        raise error
    try:
        parsed = urlsplit(uri)
        _ = parsed.port  # raises when out of range
    except ValueError as exc:
        raise error from exc
    secure = parsed.scheme == "https" or (
        parsed.scheme == "http" and parsed.hostname in LOOPBACK_HOSTS
    )
    if not secure or not parsed.hostname or "@" in parsed.netloc or "#" in uri or "*" in uri:
        raise error
    return uri


def redirect_allowed(registered: list[str], presented: str) -> bool:
    """Exact match, except that a loopback http URI may use any port."""
    if presented in registered:
        return True
    try:
        check_redirect_uri(presented)
    except OAuthError:
        return False
    wanted = urlsplit(presented)
    if wanted.scheme != "http":
        return False
    return any(
        (have.scheme, have.hostname, have.path, have.query)
        == (wanted.scheme, wanted.hostname, wanted.path, wanted.query)
        for have in map(urlsplit, registered)
    )


def _invalid(description: str) -> OAuthError:
    return OAuthError("invalid_client_metadata", description)


def parse_metadata(body: object, *, default_auth_method: str) -> ClientMetadata:
    if not isinstance(body, dict):
        raise _invalid("Client metadata must be a JSON object.")
    uris = body.get("redirect_uris")
    if not isinstance(uris, list) or not 0 < len(uris) <= MAX_REDIRECT_URIS:
        raise OAuthError("invalid_redirect_uri", "Provide between 1 and 10 redirect URIs.")
    redirect_uris = [check_redirect_uri(uri) for uri in uris]

    name = body.get("client_name", "Unnamed client")
    if (
        not isinstance(name, str)
        or not name.strip()
        or len(name) > MAX_NAME_LENGTH
        or not name.isprintable()
    ):
        raise _invalid("client_name must be 1 to 120 printable characters.")

    grant_types = body.get("grant_types", ["authorization_code"])
    if not isinstance(grant_types, list) or "authorization_code" not in grant_types:
        raise _invalid("The authorization_code grant is required.")
    # Clients list every grant they can do; keep the ones offered here (RFC 7591 3.2.1).
    grant_types = [grant for grant in GRANT_TYPES if grant in grant_types]
    if body.get("response_types", ["code"]) != ["code"]:
        raise _invalid("Only the code response type is supported.")

    method = body.get("token_endpoint_auth_method", default_auth_method)
    if method not in ("none", "client_secret_basic", "client_secret_post"):
        raise _invalid("That token endpoint authentication method is not supported.")
    return ClientMetadata(name.strip(), redirect_uris, grant_types, method)


def is_client_id_url(client_id: str) -> bool:
    return client_id.startswith("https://")


def _check_client_id_url(url: str) -> str:
    """Return the host of an acceptable Client ID Metadata Document URL."""
    error = OAuthError("invalid_client", "That client ID URL is not acceptable.")
    if len(url) > MAX_CLIENT_ID_URL_LENGTH or not url.isascii() or not url.isprintable():
        raise error
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise error from exc
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or port not in (None, 443)
        or "@" in parsed.netloc
        or "#" in url
        or parsed.path in ("", "/")
        or {".", ".."} & set(parsed.path.split("/"))
    ):
        raise error
    return parsed.hostname


def is_public_address(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value.partition("%")[0])
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            address = address.ipv4_mapped
        elif address in NAT64_PREFIX:
            address = ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
        elif any(address in network for network in TRANSLATION_NETWORKS):
            return False
    return address.is_global and not address.is_multicast


async def resolve_host(host: str) -> list[str]:
    try:
        found = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return []
    return [str(entry[4][0]) for entry in found]


class ClientMetadataFetcher:
    """Fetch and validate metadata documents, with a small expiring cache."""

    def __init__(
        self,
        *,
        resolve: Callable[[str], Awaitable[list[str]]] = resolve_host,
        transport: httpx.AsyncBaseTransport | None = None,
        ttl_seconds: int = 3600,
        max_entries: int = 100,
    ) -> None:
        self._resolve = resolve
        self._transport = transport
        self._ttl = ttl_seconds
        self._max = max_entries
        self._cache: OrderedDict[str, tuple[float, ClientMetadata]] = OrderedDict()

    def cached(self, url: str) -> bool:
        entry = self._cache.get(url)
        return entry is not None and entry[0] > time.monotonic()

    async def fetch(self, url: str) -> ClientMetadata:
        if self.cached(url):
            return self._cache[url][1]
        host = _check_client_id_url(url)
        try:
            async with asyncio.timeout(FETCH_TIMEOUT_SECONDS):
                body = await self._download(url, host)
            document = json.loads(body)
        except (TimeoutError, httpx.HTTPError, httpx.InvalidURL, ValueError, RecursionError) as exc:
            raise OAuthError("invalid_client", "The client metadata could not be read.") from exc
        metadata = parse_metadata(document, default_auth_method="none")
        if (
            document.get("client_id") != url
            or "client_name" not in document
            or "client_secret" in document
            or metadata.auth_method != "none"
        ):
            raise _invalid("The metadata document does not describe this public client.")
        self._cache[url] = (time.monotonic() + self._ttl, metadata)
        self._cache.move_to_end(url)
        while len(self._cache) > self._max:
            self._cache.popitem(last=False)
        return metadata

    async def _download(self, url: str, host: str) -> bytes:
        addresses = await self._resolve(host)
        if not addresses or not all(map(is_public_address, addresses)):
            raise OAuthError("invalid_client", "That client ID host is not allowed.")
        for address in addresses[:-1]:
            try:
                return await self._request(url, host, address)
            except (httpx.ConnectError, httpx.ConnectTimeout):
                continue
        return await self._request(url, host, addresses[-1])

    async def _request(self, url: str, host: str, address: str) -> bytes:
        refused = OAuthError("invalid_client", "The client metadata could not be read.")
        # Dial the checked address so a second DNS answer cannot redirect us, and
        # ignore proxy variables, which would resolve the name again.
        async with (
            httpx.AsyncClient(
                transport=self._transport, trust_env=False, follow_redirects=False, timeout=2.0
            ) as client,
            client.stream(
                "GET",
                httpx.URL(url).copy_with(host=address),
                headers={"Host": host, "Accept": "application/json", "Accept-Encoding": "identity"},
                extensions={"sni_hostname": host},
            ) as response,
        ):
            kind = response.headers.get("content-type", "").partition(";")[0].strip().lower()
            if (
                response.status_code != 200
                or "content-encoding" in response.headers
                or not (kind == "application/json" or kind.endswith("+json"))
            ):
                raise refused
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > MAX_DOCUMENT_BYTES:
                    raise refused
        return bytes(body)
