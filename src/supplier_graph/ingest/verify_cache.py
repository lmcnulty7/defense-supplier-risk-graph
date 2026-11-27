"""Verify the cached inputs against the SHA-256 hashes recorded when they were pulled.

Used before every offline build and after carrying a data update across an air gap: each cache directory's
`meta.json` records the hash of every parquet file it wrote, and the MENA feed snapshot's `latest.json` records the
hash of its parquet. Any mismatch or missing file fails.

  python -m supplier_graph.ingest.verify_cache     (make verify-cache)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from supplier_graph.config import CACHE, ROOT
from supplier_graph.ingest.usaspending import sha256_file

FEED_DIR = ROOT / "data" / "feeds" / "mena"


def expected_hashes(cache: Path = CACHE, feed_dir: Path = FEED_DIR) -> dict[Path, str]:
    """Every file with a recorded hash: USAspending pulls (awards, transactions) and the feed snapshot."""
    out: dict[Path, str] = {}
    for meta in sorted(cache.glob("usaspending*/*/meta.json")):
        for f in json.loads(meta.read_text()).get("files", {}).values():
            out[meta.parent / f["parquet"]] = f["sha256"]
    latest = feed_dir / "latest.json"
    if latest.exists():
        for name, h in json.loads(latest.read_text()).get("sha256", {}).items():
            out[feed_dir / name] = h
    return out


def verify(cache: Path = CACHE, feed_dir: Path = FEED_DIR) -> list[str]:
    """Problems found (empty when every file is present and matches its recorded hash)."""
    want = expected_hashes(cache, feed_dir)
    if not want:
        return [f"no hash manifests found under {cache} or {feed_dir}"]
    problems = []
    for path, h in want.items():
        if not path.exists():
            problems.append(f"missing: {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
        elif sha256_file(path) != h:
            problems.append(f"hash mismatch: {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
    return problems


def main() -> None:
    want = expected_hashes()
    problems = verify()
    if problems:
        print("cache verification FAILED:\n  " + "\n  ".join(problems))
        sys.exit(1)
    print(f"cache verified: {len(want)} files match their recorded SHA-256")


if __name__ == "__main__":
    main()
