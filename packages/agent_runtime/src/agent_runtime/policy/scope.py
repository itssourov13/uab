"""Offline deterministic scope checks (Phase 4.7). No DNS/network/subprocess."""

from __future__ import annotations

import ipaddress
import re
from typing import Any, Optional
from urllib.parse import urlparse

from agent_runtime.policy.profile import ScopeConfig


_HOST_KEYS = ("host", "hostname", "target", "ip", "address")
_URL_KEYS = ("url", "uri", "endpoint")
_PATH_KEYS = ("path", "file", "filepath", "directory", "dir")
_DOMAIN_KEYS = ("domain", "fqdn")


def _as_str(v: Any) -> Optional[str]:
    if v is None:
        return None
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, (int, float)):
        return str(v)
    return None


def extract_scope_candidates(arguments: dict[str, Any]) -> dict[str, list[str]]:
    """Pull structured targets from tool arguments (shallow + one level nested)."""
    out: dict[str, list[str]] = {
        "hosts": [],
        "urls": [],
        "domains": [],
        "paths": [],
    }

    def consider(key: str, val: Any) -> None:
        s = _as_str(val)
        if not s:
            return
        kl = key.lower()
        if kl in _HOST_KEYS:
            out["hosts"].append(s)
        elif kl in _URL_KEYS:
            out["urls"].append(s)
        elif kl in _DOMAIN_KEYS:
            out["domains"].append(s)
        elif kl in _PATH_KEYS:
            out["paths"].append(s)

    if not isinstance(arguments, dict):
        return out
    for k, v in arguments.items():
        consider(k, v)
        if isinstance(v, dict):
            for k2, v2 in v.items():
                consider(k2, v2)
        elif isinstance(v, list):
            for item in v:
                if isinstance(item, str):
                    consider(k, item)
    return out


def _host_allowed(host: str, scope: ScopeConfig) -> bool:
    host_l = host.lower().strip()
    # Strip brackets for IPv6 literals
    if host_l.startswith("[") and host_l.endswith("]"):
        host_l = host_l[1:-1]
    if scope.hosts:
        allowed = {h.lower() for h in scope.hosts}
        if host_l in allowed:
            return True
        # bare hostname match against domains later
    if scope.cidrs:
        try:
            ip = ipaddress.ip_address(host_l)
            for c in scope.cidrs:
                try:
                    if ip in ipaddress.ip_network(c, strict=False):
                        return True
                except ValueError:
                    continue
        except ValueError:
            pass
    if scope.domains:
        for d in scope.domains:
            d = d.lower().lstrip(".")
            if host_l == d or host_l.endswith("." + d):
                return True
    # If only urls/fs_roots/labels configured, hosts may not apply
    if not (scope.hosts or scope.cidrs or scope.domains):
        return True
    return False


def _url_allowed(url: str, scope: ScopeConfig) -> bool:
    try:
        parsed = urlparse(url)
    except Exception:
        return False
    host = parsed.hostname or ""
    if scope.urls:
        for u in scope.urls:
            if url == u or url.startswith(u):
                return True
        # also allow if host matches host/cidr/domain rules
    if host:
        return _host_allowed(host, scope)
    if not scope.urls and not (scope.hosts or scope.cidrs or scope.domains):
        return True
    return bool(scope.urls and any(url.startswith(u) for u in scope.urls))


def _path_allowed(path: str, scope: ScopeConfig) -> bool:
    if not scope.fs_roots:
        return True
    for root in scope.fs_roots:
        if path == root or path.startswith(root.rstrip("/") + "/") or path.startswith(root):
            return True
    return False


def evaluate_scope(
    arguments: dict[str, Any],
    scope: ScopeConfig,
) -> tuple[bool, str]:
    """Return (ok, reason). Empty scope → ok."""
    if scope.is_empty():
        return True, "no_scope_restriction"

    cands = extract_scope_candidates(arguments)
    # If arguments carry no identifiable targets, do not invent denials
    if not any(cands.values()):
        return True, "no_structured_targets"

    for h in cands["hosts"]:
        if not _host_allowed(h, scope):
            return False, f"host_out_of_scope:{h}"
    for u in cands["urls"]:
        if not _url_allowed(u, scope):
            return False, f"url_out_of_scope:{u}"
    for d in cands["domains"]:
        if not _host_allowed(d, scope):
            return False, f"domain_out_of_scope:{d}"
    for p in cands["paths"]:
        if not _path_allowed(p, scope):
            return False, f"path_out_of_scope:{p}"
    return True, "scope_ok"
