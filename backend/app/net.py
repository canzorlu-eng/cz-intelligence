"""The only door for outgoing HTTP: refuses internal networks, enforces a size limit."""
import ipaddress
import socket
from urllib.parse import urlsplit

import httpcore
import httpx

from .config import USER_AGENT
from .i18n import tr

MAX_BYTES = 10 * 1024 * 1024
# Ranges that count as is_global but can map to internal addresses (NAT64, IETF special)
_TRANSLATED = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("192.0.0.0/24"))


class BlockedAddress(httpx.TransportError):
    """The target is on an internal network or has a disallowed form."""


def public_ip(host: str, port: int) -> str:
    """Resolves the host; refuses if even one address is not on the public internet."""
    try:
        found = {info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
    except socket.gaierror as exc:
        raise httpx.ConnectError(tr("Could not resolve {host}", host=host)) from exc
    if not found or any(not _is_public(ip) for ip in found):
        raise BlockedAddress(tr("{host} is not on the public internet", host=host))
    return sorted(found, key=lambda ip: ":" in ip)[0]


def _is_public(raw: str) -> bool:
    ip = ipaddress.ip_address(raw.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_global and not ip.is_multicast and not any(ip in net for net in _TRANSLATED)


class _PublicOnly(httpcore.SyncBackend):
    """Connects to the IP that was checked, which also covers redirects and DNS rebinding."""

    def connect_tcp(self, host, port, **kwargs):
        return super().connect_tcp(public_ip(host, port), port, **kwargs)


def _client() -> httpx.Client:
    transport = httpx.HTTPTransport()
    transport._pool = httpcore.ConnectionPool(
        ssl_context=httpx.create_ssl_context(), max_connections=50, network_backend=_PublicOnly())
    return httpx.Client(transport=transport, trust_env=False, follow_redirects=True, max_redirects=4,
                        timeout=httpx.Timeout(20, connect=8), headers={"User-Agent": USER_AGENT})


_http = _client()


def request(method: str, url: str, max_bytes: int = MAX_BYTES, **kwargs) -> httpx.Response:
    if urlsplit(url).scheme not in ("http", "https"):
        raise BlockedAddress(tr("only http and https addresses are supported"))
    with _http.stream(method, url, **kwargs) as resp:
        body = bytearray()
        for chunk in resp.iter_bytes():
            body += chunk
            if len(body) > max_bytes:
                raise httpx.TransportError(tr("response is larger than {n} bytes", n=max_bytes))
        headers = {k: v for k, v in resp.headers.items() if k.lower() not in ("content-encoding", "content-length")}
        return httpx.Response(resp.status_code, headers=headers, content=bytes(body), request=resp.request)


def get(url: str, **kwargs) -> httpx.Response:
    return request("GET", url, **kwargs)


def get_json(url: str, **kwargs):
    return get(url, **kwargs).raise_for_status().json()


def domain_of(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")
