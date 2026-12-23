"""Resolve client IP addresses without trusting spoofable proxy headers."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from functools import lru_cache
from ipaddress import (
    IPv4Address,
    IPv4Network,
    IPv6Address,
    IPv6Network,
    ip_address,
    ip_network,
)

from starlette.requests import Request

logger = logging.getLogger(__name__)

IPAddress = IPv4Address | IPv6Address
IPNetwork = IPv4Network | IPv6Network


def _parse_ip(value: str) -> IPAddress | None:
    candidate = value.strip()
    if not candidate:
        return None

    host = candidate
    if candidate.startswith("[") and "]" in candidate:
        address_part, _, suffix = candidate[1:].partition("]")
        if suffix and not suffix.startswith(":"):
            return None
        host = address_part
    elif candidate.count(":") == 1 and "." in candidate:
        address_part, _, port = candidate.rpartition(":")
        if not port.isdigit():
            return None
        host = address_part

    try:
        address = ip_address(host)
    except ValueError:
        return None
    if isinstance(address, IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


@lru_cache(maxsize=32)
def _parse_networks(values: tuple[str, ...]) -> tuple[IPNetwork, ...]:
    networks: list[IPNetwork] = []
    for value in values:
        candidate = value.strip()
        if not candidate:
            continue
        try:
            networks.append(ip_network(candidate, strict=False))
        except ValueError:
            logger.warning("Ignoring invalid trusted proxy entry: %s", value)
    return tuple(networks)


def _is_trusted(address: IPAddress, networks: Sequence[IPNetwork]) -> bool:
    return any(
        address.version == network.version and address in network
        for network in networks
    )


def resolve_client_ip(
    request: Request,
    trusted_proxies: Sequence[str] = (),
) -> str:
    """Return the client IP, honoring forwarded headers only from trusted peers.

    When the direct peer is not a configured proxy, ``X-Forwarded-For`` is
    ignored entirely. For trusted peers the header chain is walked right to
    left so client-supplied prefix entries cannot spoof the address.
    """
    peer_raw = request.client.host if request.client else ""
    peer = _parse_ip(peer_raw)
    if peer is None:
        return peer_raw.strip() or "unknown"

    networks = _parse_networks(tuple(trusted_proxies))
    if not networks or not _is_trusted(peer, networks):
        return str(peer)

    header_values = request.headers.getlist("x-forwarded-for")
    if not header_values:
        return str(peer)

    forwarded: list[IPAddress] = []
    for entry in ",".join(header_values).split(","):
        if not entry.strip():
            continue
        parsed = _parse_ip(entry)
        if parsed is None:
            logger.debug("Malformed X-Forwarded-For entry ignored")
            return str(peer)
        forwarded.append(parsed)

    for address in reversed(forwarded):
        if not _is_trusted(address, networks):
            return str(address)
    if forwarded:
        return str(forwarded[0])
    return str(peer)
