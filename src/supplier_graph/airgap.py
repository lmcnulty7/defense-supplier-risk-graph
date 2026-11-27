"""Air-gap check: the app works with no network, and nothing in it even tries to reach one.

Renders every tab headlessly (Streamlit AppTest) with a socket guard that blocks and records any connection to a
non-loopback address, verifies the cached inputs against their recorded hashes, and optionally polls the running
server's health endpoint. Run inside the container started with `docker run --network none` (`make airgap-check`), or
directly (`python -m supplier_graph.airgap`); `tests/test_airgap.py` runs the same check in the test suite.
"""

from __future__ import annotations

import argparse
import ipaddress
import os
import socket
import sys
import time
import urllib.request
from contextlib import contextmanager

from supplier_graph.config import ROOT

TABS = ("Overview", "What if it fails?", "Supplier risk table", "Likelihood x impact", "Graph explorer",
        "Office view", "Ask the agent", "About the data")


class OutboundBlocked(OSError):
    pass


def _is_local(address) -> bool:
    if not isinstance(address, tuple) or not address:
        return True  # AF_UNIX paths and the like
    host = str(address[0])
    if host in ("localhost", ""):
        return True
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError:
        return False  # a hostname other than localhost would need DNS: treat as outbound


@contextmanager
def no_outbound(attempts: list):
    """Block (and record) every socket connection to a non-loopback address for the duration."""
    real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def connect(self, address):
        if not _is_local(address):
            attempts.append(repr(address))
            raise OutboundBlocked(f"outbound connection blocked: {address!r}")
        return real_connect(self, address)

    def connect_ex(self, address):
        if not _is_local(address):
            attempts.append(repr(address))
            return 111  # ECONNREFUSED
        return real_connect_ex(self, address)

    def getaddrinfo(host, *a, **k):
        if host not in (None, "localhost", "127.0.0.1", "::1") and not _is_local((host, 0)):
            attempts.append(f"DNS lookup {host!r}")
            raise OutboundBlocked(f"DNS lookup blocked: {host!r}")
        return real_getaddrinfo(host, *a, **k)

    socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo = connect, connect_ex, getaddrinfo
    try:
        yield attempts
    finally:
        socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo = (real_connect, real_connect_ex,
                                                                              real_getaddrinfo)


def check_tabs(timeout: int = 300) -> dict:
    """Render every tab with outbound connections blocked. Returns {"errors": {tab: message}, "outbound": [...]}."""
    from streamlit.testing.v1 import AppTest
    attempts: list[str] = []
    errors: dict[str, str] = {}
    with no_outbound(attempts):
        for tab in TABS:
            at = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=timeout)
            at.session_state["tab"] = tab
            at.run()
            if at.exception:
                errors[tab] = str(at.exception[0].value)[:300]
    return {"errors": errors, "outbound": attempts}


def wait_healthy(url: str, seconds: int = 120) -> bool:
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            if direct.open(f"{url}/_stcore/health", timeout=2).read() == b"ok":
                return True
        except OSError:
            time.sleep(1)
    return False


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", help="also require the running server at this URL to report healthy")
    a = ap.parse_args()
    from supplier_graph.ingest.verify_cache import verify
    failures = [f"cache: {p}" for p in verify()]
    if a.url and not wait_healthy(a.url):
        failures.append(f"server at {a.url} never reported healthy")
    res = check_tabs()
    failures += [f"tab {t!r}: {e}" for t, e in res["errors"].items()]
    failures += [f"outbound attempt: {x}" for x in res["outbound"]]
    key = "set" if os.environ.get("ANTHROPIC_API_KEY") else "not set (agent off, as expected offline)"
    if failures:
        print("AIR-GAP CHECK FAILED:\n  " + "\n  ".join(failures))
        sys.exit(1)
    print(f"air-gap check passed: cache verified, {len(TABS)} tabs rendered, 0 outbound attempts, API key {key}"
          + (f", {a.url} healthy" if a.url else ""))


if __name__ == "__main__":
    main()
