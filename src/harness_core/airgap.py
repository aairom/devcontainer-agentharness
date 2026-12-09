"""In-process "air gap": refuse every connection that leaves the machine or the local network, and record the tries.

This is a teaching tool, not a security boundary: it patches Python's ``socket`` module, so it only sees code running
in this process (the whole harness, its HTTP clients and the knowledge engine). A real air gap is the network cable.
Allowed: loopback, private (RFC1918), link-local addresses, ``localhost`` and ``*.internal`` host names such as
``host.containers.internal`` (how the container reaches the model on the host).
"""
from __future__ import annotations

import ipaddress
import socket
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Self

LOCAL_NAMES = {"localhost", "ip6-localhost"}


class AirGapError(OSError):
    """Raised instead of connecting to a host outside the local network."""


def is_local_host(host: str | bytes | None) -> bool:
    """True for names and addresses that stay on this machine or its local network."""
    if host is None or host == "":
        return True  # wildcard bind / unspecified: nothing leaves the machine
    name = host.decode() if isinstance(host, bytes) else str(host)
    name = name.strip("[]").lower()
    if name in LOCAL_NAMES or name.endswith((".internal", ".localhost")):
        return True
    try:
        address = ipaddress.ip_address(name.split("%")[0])
    except ValueError:
        return False  # a public-looking host name
    return address.is_loopback or address.is_private or address.is_link_local or address.is_unspecified


class AirGap:
    """Context manager: while active, non-local DNS lookups and connects fail and are recorded in ``blocked``."""

    def __init__(self) -> None:
        self.blocked: list[str] = []
        self._saved: dict[str, Any] = {}

    def _note(self, host: str) -> None:
        if host not in self.blocked:
            self.blocked.append(host)

    def __enter__(self) -> Self:
        gate = self
        real_getaddrinfo = socket.getaddrinfo
        real_connect = socket.socket.connect
        real_connect_ex = socket.socket.connect_ex
        self._saved = {"getaddrinfo": real_getaddrinfo, "connect": real_connect, "connect_ex": real_connect_ex}

        def getaddrinfo(host, *args, **kwargs):
            if not is_local_host(host):
                gate._note(str(host))
                raise socket.gaierror(socket.EAI_NONAME, f"air gap: lookup of {host} blocked")
            return real_getaddrinfo(host, *args, **kwargs)

        def _address_host(address: Any) -> Any:
            return address[0] if isinstance(address, tuple) and address else None

        def connect(sock, address):
            host = _address_host(address)
            if sock.family != socket.AF_UNIX and not is_local_host(host):
                gate._note(str(host))
                raise AirGapError(f"air gap: connection to {host} blocked")
            return real_connect(sock, address)

        def connect_ex(sock, address):
            host = _address_host(address)
            if sock.family != socket.AF_UNIX and not is_local_host(host):
                gate._note(str(host))
                return 101  # ENETUNREACH-like: connect_ex reports errors by return value
            return real_connect_ex(sock, address)

        socket.getaddrinfo = getaddrinfo
        socket.socket.connect = connect
        socket.socket.connect_ex = connect_ex
        return self

    def __exit__(self, *exc: object) -> None:
        socket.getaddrinfo = self._saved["getaddrinfo"]
        socket.socket.connect = self._saved["connect"]
        socket.socket.connect_ex = self._saved["connect_ex"]


@contextmanager
def air_gap() -> Iterator[AirGap]:
    """``with air_gap() as gate: ...`` then read ``gate.blocked``."""
    with AirGap() as gate:
        yield gate
