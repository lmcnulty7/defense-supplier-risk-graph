"""Air-gap readiness: every tab renders with all non-loopback connections blocked, and none is even attempted; the
cached inputs match the hashes recorded when they were pulled."""

import socket

import pytest

from supplier_graph.airgap import OutboundBlocked, check_tabs, no_outbound
from supplier_graph.ingest.verify_cache import expected_hashes, verify


def test_guard_blocks_and_records_outbound_but_allows_loopback():
    attempts: list = []
    with no_outbound(attempts):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        with pytest.raises(OutboundBlocked):
            s.connect(("93.184.216.34", 443))
        s.close()
        with pytest.raises(OutboundBlocked):
            socket.getaddrinfo("api.anthropic.com", 443)
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        c = socket.socket()
        c.connect(listener.getsockname())  # loopback is fine
        c.close()
        listener.close()
    assert len(attempts) == 2
    assert socket.socket.connect is not None and socket.getaddrinfo("localhost", 0)  # restored


@pytest.mark.data
def test_every_tab_renders_with_no_network(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    res = check_tabs()
    assert res["errors"] == {}, res["errors"]
    assert res["outbound"] == [], res["outbound"]


def test_cached_inputs_match_recorded_hashes():
    want = expected_hashes()
    assert len(want) >= 4  # awards, subawards, transactions, feed snapshot
    assert verify() == []


def test_verify_catches_a_changed_file(tmp_path):
    import json
    d = tmp_path / "cache" / "usaspending" / "k"
    d.mkdir(parents=True)
    (d / "x.parquet").write_bytes(b"original")
    import hashlib
    (d / "meta.json").write_text(json.dumps({"files": {"x": {"parquet": "x.parquet",
                                                               "sha256": hashlib.sha256(b"original").hexdigest()}}}))
    assert verify(tmp_path / "cache", tmp_path / "feeds") == []
    (d / "x.parquet").write_bytes(b"tampered")
    assert verify(tmp_path / "cache", tmp_path / "feeds") and "hash mismatch" in verify(tmp_path / "cache",
                                                                                         tmp_path / "feeds")[0]
