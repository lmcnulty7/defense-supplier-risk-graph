"""Data-quality gate for each data refresh: integrity, schema, completeness, scope, resolution, drift, freshness.

Each check has a level: PASS, WARN (look at it on the next working day) or FAIL (would page someone: the refresh
must not reach the app). `make dq` writes reports/data_quality.{json,md} and exits non-zero on any FAIL.

Thresholds are set from what this pipeline needs, not tuned to today's values: a truncated download, a broken
identifier column or an out-of-scope pull should stop a refresh; a slow drift should be looked at. With only one
snapshot so far, drift compares a refresh with the previous committed report; on the first run there is no baseline.

  python -m supplier_graph.dq [--allow-stale]    (make dq; CI passes --allow-stale because it checks the committed
                                                  snapshot, not a live system)
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from supplier_graph.config import CACHE, REPORTS
from supplier_graph.stage import connect

OUT_JSON, OUT_MD = REPORTS / "data_quality.json", REPORTS / "data_quality.md"
STALE_WARN_DAYS, STALE_PAGE_DAYS = 45, 120
DRIFT_WARN_POINTS = 2.0  # identifier-resolved share moving by more than this many percentage points

REQUIRED = {
    "awards_scope": ["award_id", "supplier_id", "recipient_uei", "office_code", "psc", "obl_pos", "is_sole_source",
                     "pop_country", "er_method"],
    "subawards_scope": ["subaward_id", "prime_award_id", "sub_supplier_id", "amt_pos", "pop_country", "er_method"],
    "transactions": ["contract_award_unique_key", "action_date", "action_type_code", "modification_number",
                     "awarding_office_code", "product_or_service_code", "recipient_uei", "federal_action_obligation"],
}


@dataclass
class Check:
    group: str
    name: str
    value: float | int | str
    rule: str
    level: str  # PASS | WARN | FAIL


def measure() -> dict:
    """Every number the checks look at, from the staged DuckDB, the cache manifests and the transactions file."""
    from supplier_graph.headline import pull_meta
    from supplier_graph.ingest.verify_cache import verify
    con = connect(read_only=True)
    q = lambda s: con.execute(s).fetchone()  # noqa: E731
    tx = sorted((CACHE / "usaspending_tx").glob("*/transactions.parquet"))[0]
    tx_meta = json.loads((tx.parent / "meta.json").read_text())
    meta = pull_meta()
    m: dict = {"hash_problems": verify()}
    m["columns"] = {t: [c[0] for c in con.execute(f"DESCRIBE {t}").fetchall()] for t in ("awards_scope",
                                                                                         "subawards_scope")}
    m["columns"]["transactions"] = [c[0] for c in con.execute(f"DESCRIBE SELECT * FROM '{tx}'").fetchall()]
    m["rows"] = {"awards": q("SELECT count(*) FROM awards")[0], "subawards": q("SELECT count(*) FROM subawards")[0],
                 "transactions": q(f"SELECT count(*) FROM '{tx}'")[0]}
    m["manifest_rows"] = {"awards": meta["files"]["prime"]["rows"], "subawards": meta["files"]["subawards"]["rows"],
                          "transactions": tx_meta["files"]["transactions"]["rows"]}
    n, dup, uei, sup, off, psc, pop, neg, scope = q(
        """SELECT count(*), count(*) - count(DISTINCT award_id), avg((recipient_uei IS NULL)::int),
                  avg((supplier_id IS NULL)::int), avg((office_code IS NULL)::int), avg((psc IS NULL)::int),
                  avg((pop_country IS NULL)::int), count(*) FILTER (WHERE obl_pos < 0),
                  avg((psc NOT LIKE 'J%')::int) FROM awards_scope""")
    m["awards"] = {"n": n, "duplicate_ids": dup, "null_uei": uei, "unresolved": sup, "null_office": off,
                   "null_psc": psc, "null_pop_country": pop, "negative_obligations": neg, "out_of_scope_psc": scope}
    sn, sunres, orphan = q("""SELECT count(*), avg((s.sub_supplier_id IS NULL)::int),
                                     count(*) FILTER (WHERE a.award_id IS NULL)
                              FROM subawards_scope s LEFT JOIN awards_scope a ON a.award_id = s.prime_award_id""")
    m["subawards"] = {"n": sn, "unresolved": sunres, "orphans": orphan,
                      "dropped_out_of_scope_share": 1 - sn / m["rows"]["subawards"] if m["rows"]["subawards"] else 0}
    ident = q("""SELECT avg((er_method IN ('uei', 'cage'))::int) FROM (SELECT er_method FROM awards_scope
                 UNION ALL SELECT er_method FROM subawards_scope)""")[0]
    m["identifier_resolved_share"] = ident
    t_uei, t_off, t_psc = q(f"""SELECT avg((recipient_uei IS NULL)::int), avg((awarding_office_code IS NULL)::int),
                                       avg((product_or_service_code IS NULL)::int) FROM '{tx}'""")
    m["transactions"] = {"null_uei": t_uei, "null_office": t_off, "null_psc": t_psc}
    m["pulled_at_utc"] = meta["pulled_at_utc"]
    con.close()
    return m


def _lvl(ok: bool, bad: str = "FAIL") -> str:
    return "PASS" if ok else bad


def checks(m: dict, now: datetime, baseline: dict | None = None, allow_stale: bool = False) -> list[Check]:
    """The rules, as a pure function of the measurements (so they can be tested on synthetic inputs)."""
    c: list[Check] = []
    add = lambda g, n, v, r, lvl: c.append(Check(g, n, v, r, lvl))  # noqa: E731
    add("integrity", "cached files match recorded SHA-256", len(m["hash_problems"]), "0 problems",
        _lvl(not m["hash_problems"]))
    for k in ("awards", "subawards", "transactions"):
        add("integrity", f"{k} rows equal the download manifest", m["rows"][k], f"= {m['manifest_rows'][k]:,}",
            _lvl(m["rows"][k] == m["manifest_rows"][k]))
    for t, cols in REQUIRED.items():
        missing = [x for x in cols if x not in m["columns"][t]]
        add("schema", f"{t} has the required columns", ", ".join(missing) or "none missing", "all present",
            _lvl(not missing))
    a, s, t = m["awards"], m["subawards"], m["transactions"]
    add("completeness", "awards: duplicate award IDs", a["duplicate_ids"], "0", _lvl(a["duplicate_ids"] == 0))
    for key, label, limit in (("null_uei", "awards: missing recipient UEI", 0.01),
                              ("unresolved", "awards: unresolved supplier", 0.01),
                              ("null_office", "awards: missing awarding office", 0.01),
                              ("null_psc", "awards: missing service code", 0.0)):
        add("completeness", label, round(a[key], 4), f"<= {limit:.0%}", _lvl(a[key] <= limit))
    add("completeness", "awards: missing place-of-performance country", round(a["null_pop_country"], 4), "<= 10%",
        _lvl(a["null_pop_country"] <= 0.10, "WARN"))
    for key, label in (("null_uei", "transactions: missing UEI"), ("null_office", "transactions: missing office"),
                       ("null_psc", "transactions: missing service code")):
        add("completeness", label, round(t[key], 4), "<= 1%", _lvl(t[key] <= 0.01))
    add("scope", "awards outside PSC category J", round(a["out_of_scope_psc"], 4), "0", _lvl(a["out_of_scope_psc"] == 0))
    add("scope", "awards with negative obligations after flooring", a["negative_obligations"], "0",
        _lvl(a["negative_obligations"] == 0))
    add("scope", "subawards whose prime award is out of scope (dropped)", round(s["dropped_out_of_scope_share"], 4),
        "<= 5%", _lvl(s["dropped_out_of_scope_share"] <= 0.05, "WARN"))
    add("resolution", "subawards: unresolved supplier", round(s["unresolved"], 4), "<= 5%", _lvl(s["unresolved"] <= 0.05))
    add("resolution", "subawards: prime award missing from the graph", s["orphans"], "0", _lvl(s["orphans"] == 0))
    add("resolution", "records resolved by identifier (UEI or CAGE)", round(m["identifier_resolved_share"], 4),
        ">= 95%", _lvl(m["identifier_resolved_share"] >= 0.95))
    if baseline and "identifier_resolved_share" in baseline:
        moved = abs(m["identifier_resolved_share"] - baseline["identifier_resolved_share"]) * 100
        add("drift", "identifier-resolved share vs previous refresh", round(moved, 2),
            f"<= {DRIFT_WARN_POINTS} points", _lvl(moved <= DRIFT_WARN_POINTS, "WARN"))
    else:
        add("drift", "identifier-resolved share vs previous refresh", "no baseline", "first refresh", "PASS")
    age = (now - datetime.fromisoformat(m["pulled_at_utc"])).days
    level = "PASS" if age <= STALE_WARN_DAYS else "WARN" if age <= STALE_PAGE_DAYS or allow_stale else "FAIL"
    add("freshness", "days since the USAspending pull", age,
        f"warn > {STALE_WARN_DAYS}, page > {STALE_PAGE_DAYS}" + (" (not paged: committed snapshot)" if allow_stale
                                                                  else ""), level)
    return c


def report_md(cs: list[Check], m: dict, now: datetime) -> str:
    n = {lvl: sum(x.level == lvl for x in cs) for lvl in ("PASS", "WARN", "FAIL")}
    rows = "\n".join(f"| {x.group} | {x.name} | {x.value} | {x.rule} | **{x.level}** |" for x in cs)
    return f"""# Data quality

Checked {now.isoformat(timespec='seconds')} by `make dq` on the pull of {m['pulled_at_utc'][:10]}.
**{n['PASS']} pass, {n['WARN']} warn, {n['FAIL']} fail.** FAIL would page someone (the refresh must not reach the
app); WARN is for the next working day. Rules: `src/supplier_graph/dq.py`.

| group | check | value | rule | level |
|---|---|---|---|---|
{rows}

Limits: one snapshot so far, so drift compares a refresh with the previous committed report; thresholds come from
what the pipeline needs (complete identifiers, the PSC J scope, full downloads), not from a history of incidents.
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--allow-stale", action="store_true", help="report staleness as WARN, never FAIL")
    a = ap.parse_args()
    baseline = json.loads(OUT_JSON.read_text()).get("measurements") if OUT_JSON.exists() else None
    m = measure()
    now = datetime.now(UTC)
    cs = checks(m, now, baseline, a.allow_stale)
    OUT_JSON.write_text(json.dumps({"checked_at_utc": now.isoformat(), "measurements": m,
                                    "checks": [asdict(x) for x in cs]}, indent=2, default=str))
    OUT_MD.write_text(report_md(cs, m, now))
    fails = [x for x in cs if x.level == "FAIL"]
    print(OUT_MD.read_text().splitlines()[3])
    if fails:
        print("FAIL:\n  " + "\n  ".join(f"{x.name}: {x.value} (rule {x.rule})" for x in fails))
        sys.exit(1)


if __name__ == "__main__":
    main()
