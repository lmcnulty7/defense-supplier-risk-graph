"""Alternatives backtest: does the "who else does this work" ranking predict who actually replaces a supplier?

Implements docs/alternatives_backtest_protocol.md (fixed before scoring). Events are (office, 4-character PSC,
terminated supplier) triples from USAspending contract transactions; truth is the first new award from the same office
and PSC to a different company within 12 months. Every ranking uses only transactions dated before the termination.
The tool ranking is `rank_alternatives`, the same function the app and the `what_if_remove` tool use.

  python -m supplier_graph.risk.alternatives_backtest   (make alt-backtest) -> reports/alternatives_backtest.{json,md}
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import UTC, datetime

import numpy as np
import pandas as pd

from supplier_graph.config import CACHE, REPORTS
from supplier_graph.graph.queries import rank_alternatives
from supplier_graph.risk.backtest import CLUSTER_OFFICES

TERMINATION_CODES = ("E", "F", "X", "N")
LAST_EVENT = pd.Timestamp("2024-09-30")  # a full 12 months of follow-up before the data ends (2025-09-30)
WINDOW_DAYS = 365
TOP_K = 5
N_BOOT, SEED = 2000, 20261127
METHODS = ("tool", "national", "incumbents", "random")
OUT_JSON, OUT_MD = REPORTS / "alternatives_backtest.json", REPORTS / "alternatives_backtest.md"


def load_transactions() -> pd.DataFrame:
    paths = sorted((CACHE / "usaspending_tx").glob("*/transactions.parquet"))
    if len(paths) != 1:
        raise RuntimeError(f"expected one cached transactions file, found {len(paths)}; run `make pull-tx`")
    cols = ["contract_award_unique_key", "action_date", "action_type_code", "modification_number",
            "awarding_office_code", "product_or_service_code", "recipient_uei", "recipient_parent_uei",
            "federal_action_obligation"]
    t = pd.read_parquet(paths[0], columns=cols).rename(columns={
        "contract_award_unique_key": "award", "action_type_code": "act", "modification_number": "mod",
        "awarding_office_code": "office", "product_or_service_code": "psc", "recipient_uei": "uei",
        "recipient_parent_uei": "parent", "federal_action_obligation": "fao"})
    t["date"] = pd.to_datetime(t["action_date"])
    t["fao"] = pd.to_numeric(t["fao"], errors="coerce").fillna(0.0)  # stored as text in the cache
    return t.dropna(subset=["office", "psc", "uei"])


@dataclass
class Event:
    office: str
    psc: str
    uei: str
    parent: str | None
    date: pd.Timestamp
    truth: list[str] = field(default_factory=list)  # suppliers receiving the first qualifying award (may be empty)


def events(t: pd.DataFrame) -> list[Event]:
    term = t[t["act"].isin(TERMINATION_CODES)]
    first = (term.groupby(["office", "psc", "uei"], as_index=False)
             .agg(date=("date", "min"), parent=("parent", lambda s: s.dropna().mode().iloc[0] if s.notna().any()
                                                else None)))
    first = first[first["date"] <= LAST_EVENT].sort_values(["date", "office", "psc", "uei"])
    base = t[t["mod"] == "0"][["office", "psc", "uei", "parent", "date"]]
    out = []
    for r in first.itertuples(index=False):
        ev = Event(r.office, r.psc, r.uei, r.parent, r.date)
        win = base[(base["office"] == ev.office) & (base["psc"] == ev.psc) & (base["date"] > ev.date)
                   & (base["date"] <= ev.date + pd.Timedelta(days=WINDOW_DAYS))]
        win = win[[not same_company(ev, u, par) for u, par in zip(win["uei"], win["parent"], strict=True)]]
        if len(win):
            first_day = win["date"].min()
            ev.truth = sorted(set(win.loc[win["date"] == first_day, "uei"]))
        out.append(ev)
    return out


def same_company(ev: Event, uei: str, parent: str | None) -> bool:
    family = {ev.uei} | ({ev.parent} if ev.parent else set())
    return uei in family or (parent is not None and isinstance(parent, str) and parent in family)


def _per_supplier(rows: pd.DataFrame) -> dict[str, float]:
    """Positive obligations per award (before the event), summed per supplier."""
    if not len(rows):
        return {}
    per_award = rows.groupby(["award", "uei"])["fao"].sum().clip(lower=0.0)
    return per_award.groupby(level="uei").sum().to_dict()


def rankings(t: pd.DataFrame, ev: Event) -> dict[str, list[str]]:
    """Point-in-time candidate rankings for one event (only transactions dated before it)."""
    past = t[t["date"] < ev.date]
    in_psc = past[past["psc"] == ev.psc]
    parents = in_psc.drop_duplicates("uei").set_index("uei")["parent"].to_dict()
    psc_obl = {u: v for u, v in _per_supplier(in_psc).items() if not same_company(ev, u, parents.get(u))}
    serves = {u for u in in_psc.loc[in_psc["office"] == ev.office, "uei"].unique() if u in psc_obl}
    at_office = past[past["office"] == ev.office]
    off_parents = at_office.drop_duplicates("uei").set_index("uei")["parent"].to_dict()
    office_obl = {u: v for u, v in _per_supplier(at_office).items()
                  if not same_company(ev, u, off_parents.get(u))}
    return {"tool": rank_alternatives(psc_obl, serves),
            "national": rank_alternatives(psc_obl, set()),
            "incumbents": sorted(office_obl, key=lambda u: (-round(office_obl[u], 2), u))}


def best_rank(ranked: list[str], truth: list[str]) -> int | None:
    pos = {u: i + 1 for i, u in enumerate(ranked)}
    hits = [pos[u] for u in truth if u in pos]
    return min(hits) if hits else None


def random_expectations(n: int, m: int, k: int = TOP_K) -> dict[str, float]:
    """Exact expected Hit@1, Hit@k and reciprocal rank when m truth suppliers sit in a random order of n."""
    if n <= 0 or m <= 0:
        return {"hit1": 0.0, "hitk": 0.0, "rr": 0.0}
    total = math.comb(n, m)
    # P(no truth supplier in the top k) = C(n-m, k) / C(n, k); every supplier is in the top k when n <= k
    hitk = 1.0 if n <= k else 1.0 - math.comb(n - m, k) / math.comb(n, k)
    rr = sum(math.comb(n - r, m - 1) / total / r for r in range(1, n - m + 2))
    return {"hit1": m / n, "hitk": hitk, "rr": rr}


def score_events(t: pd.DataFrame, evs: list[Event]) -> pd.DataFrame:
    rows = []
    for ev in evs:
        r = {"office": ev.office, "psc": ev.psc, "uei": ev.uei, "date": ev.date.date().isoformat(),
             "replaced": bool(ev.truth), "truth": ev.truth}
        if ev.truth:
            ranks = rankings(t, ev)
            pool = set(ranks["tool"])
            r["covered"] = any(u in pool for u in ev.truth)
            r["pool_size"] = len(pool)
            for mth in ("tool", "national", "incumbents"):
                b = best_rank(ranks[mth], ev.truth)
                r[f"{mth}_rank"] = b
                r[f"{mth}_hit1"] = float(b == 1)
                r[f"{mth}_hitk"] = float(b is not None and b <= TOP_K)
                r[f"{mth}_rr"] = 1.0 / b if b else 0.0
            rnd = random_expectations(len(pool), sum(u in pool for u in ev.truth))
            r.update({"random_hit1": rnd["hit1"], "random_hitk": rnd["hitk"], "random_rr": rnd["rr"]})
        rows.append(r)
    return pd.DataFrame(rows)


def _boot(df: pd.DataFrame, cols: list[str], rng: np.random.Generator) -> dict[str, list[float]]:
    """Office-cluster bootstrap of the mean of each column: 95% percentile interval."""
    offices = df["office"].unique()
    groups = {o: df.loc[df["office"] == o, cols].to_numpy() for o in offices}
    sums = np.array([groups[o].sum(axis=0) for o in offices])
    counts = np.array([len(groups[o]) for o in offices])
    out = np.empty((N_BOOT, len(cols)))
    for b in range(N_BOOT):
        idx = rng.integers(0, len(offices), len(offices))
        out[b] = sums[idx].sum(axis=0) / counts[idx].sum()
    lo, hi = np.percentile(out, [2.5, 97.5], axis=0)
    return {c: [round(float(lo[i]), 4), round(float(hi[i]), 4)] for i, c in enumerate(cols)}


def summarize(scored: pd.DataFrame, seed: int = SEED) -> dict:
    rng = np.random.default_rng(seed)
    rep = scored[scored["replaced"]].copy()
    res = {"n_events": int(len(scored)), "n_offices": int(scored["office"].nunique()),
           "n_replaced": int(len(rep)), "replaced_share": round(float(scored["replaced"].mean()), 4),
           "no_replacement_share": round(1 - float(scored["replaced"].mean()), 4)}
    if not len(rep):
        return res
    res["coverage"] = round(float(rep["covered"].mean()), 4)
    metrics = {}
    cols = []
    for mth in METHODS:
        for m in ("hit1", "hitk", "rr"):
            cols.append(f"{mth}_{m}")
    for mth in ("national", "incumbents", "random"):  # paired differences: tool minus baseline
        for m in ("hit1", "hitk", "rr"):
            rep[f"diff_{mth}_{m}"] = rep[f"tool_{m}"] - rep[f"{mth}_{m}"]
            cols.append(f"diff_{mth}_{m}")
    ci = _boot(rep, cols, rng)
    for c in cols:
        metrics[c] = {"mean": round(float(rep[c].mean()), 4), "ci": ci[c]}
    res["metrics"] = metrics
    res["n_replaced_offices"] = int(rep["office"].nunique())
    return res


def decide(all_: dict, wo: dict) -> dict:
    """The protocol's decision rule: Hit@5 beats random and national leaders, paired 95% intervals above zero, with
    and without the Yokosuka office."""
    def beats(r: dict, base: str) -> bool:
        return r.get("metrics", {}).get(f"diff_{base}_hitk", {}).get("ci", [0, 0])[0] > 0
    checks = {f"{scope}_beats_{b}": beats(r, b) for scope, r in (("all", all_), ("without_cluster", wo))
              for b in ("random", "national")}
    return {"useful": all(checks.values()), "checks": checks}


def run() -> dict:
    t = load_transactions()
    evs = events(t)
    scored = score_events(t, evs)
    all_ = summarize(scored)
    wo = summarize(scored[~scored["office"].isin(CLUSTER_OFFICES)].reset_index(drop=True))
    res = {"generated_at_utc": datetime.now(UTC).isoformat(), "protocol": "docs/alternatives_backtest_protocol.md",
           "top_k": TOP_K, "window_days": WINDOW_DAYS, "last_event_date": LAST_EVENT.date().isoformat(),
           "cluster_offices": list(CLUSTER_OFFICES), "all": all_, "without_cluster": wo,
           "decision": decide(all_, wo),
           "events_by_fy": scored.assign(fy=pd.to_datetime(scored["date"]).map(
               lambda d: d.year + (1 if d.month >= 10 else 0))).groupby("fy")["replaced"].agg(["count", "sum"])
           .rename(columns={"count": "events", "sum": "replaced"}).astype(int).reset_index().to_dict("records")}
    OUT_JSON.write_text(json.dumps(res, indent=2))
    OUT_MD.write_text(report_md(res))
    return res


def _fmt(r: dict, key: str, pct: bool = True) -> str:
    m = r["metrics"][key]
    f = (lambda x: f"{x * 100:.1f}%") if pct else (lambda x: f"{x:.3f}")
    return f"{f(m['mean'])} [{f(m['ci'][0])}, {f(m['ci'][1])}]"


def _diff(r: dict, key: str, pct: bool = True) -> str:
    m = r["metrics"][key]
    f = (lambda x: f"{x * 100:+.1f} pts") if pct else (lambda x: f"{x:+.3f}")
    return f"{f(m['mean'])} [{f(m['ci'][0])}, {f(m['ci'][1])}]"


def report_md(res: dict) -> str:
    def table(r: dict) -> str:
        lines = ["| method | Hit@1 | Hit@5 | MRR |", "|---|---|---|---|"]
        names = {"tool": "Tool ranking (serves office first, then PSC obligations)",
                 "national": "National PSC leaders", "incumbents": "Office incumbents (any PSC)",
                 "random": "Random order of the tool's candidates (expected)"}
        for mth in METHODS:
            lines.append(f"| {names[mth]} | {_fmt(r, f'{mth}_hit1')} | {_fmt(r, f'{mth}_hitk')} | "
                         f"{_fmt(r, f'{mth}_rr', pct=False)} |")
        lines += ["", "Paired difference, tool minus baseline (office-bootstrap 95% interval):", "",
                  "| baseline | Hit@1 | Hit@5 | MRR |", "|---|---|---|---|"]
        for b in ("national", "incumbents", "random"):
            lines.append(f"| {names[b]} | {_diff(r, f'diff_{b}_hit1')} | {_diff(r, f'diff_{b}_hitk')} | "
                         f"{_diff(r, f'diff_{b}_rr', pct=False)} |")
        return "\n".join(lines)

    a, w, d = res["all"], res["without_cluster"], res["decision"]
    verdict = ("**Useful** by the protocol's rule: Hit@5 beats random and the national leaders, with paired 95% "
               "intervals above zero, with and without the Yokosuka office." if d["useful"] else
               "**Not useful by the protocol's rule** (Hit@5 must beat random and the national leaders with paired "
               "95% intervals above zero, with and without the Yokosuka office). Failed checks: "
               + ", ".join(k for k, v in d["checks"].items() if not v) + ".")
    fy = ", ".join(f"FY{r['fy']}: {r['replaced']}/{r['events']}" for r in res["events_by_fy"])
    return f"""# Alternatives backtest: does "who else does this work" predict who actually replaces a supplier?

Generated {res['generated_at_utc']} by `make alt-backtest` from cached USAspending transactions. Protocol (fixed
before scoring): [`docs/alternatives_backtest_protocol.md`](../docs/alternatives_backtest_protocol.md). Portfolio
project on public data; fictional customer; not used by, endorsed by, or built for the DoD or any company.

## Bottom line

{verdict}

* **Events:** {a['n_events']} terminations (office, 4-character PSC, supplier) from FY2022 to FY2024 at
  {a['n_offices']} offices. {a['n_replaced']} ({a['replaced_share'] * 100:.1f}%) saw a new award for the same work
  from the same office to a different company within 12 months; {a['no_replacement_share'] * 100:.1f}% saw none.
  By termination year (replaced/events): {fy}.
* **Coverage:** in {a['coverage'] * 100:.1f}% of replaced events the replacement had awards in that service code
  before the termination, so any ranking could find it; the rest were new to that work.
* **Ranking:** tool Hit@5 {_fmt(a, 'tool_hitk')} vs national leaders {_fmt(a, 'national_hitk')}, office incumbents
  {_fmt(a, 'incumbents_hitk')}, random {_fmt(a, 'random_hitk')}.
* **Caveat:** a "replacement" here is the office's next award for the same work, not proven substitution; offices
  that buy from many suppliers routinely inflate every method's hit rate equally.

## All events ({a['n_replaced']} replaced events, {a['n_replaced_offices']} offices)

{table(a)}

## Without the Yokosuka office ({w['n_replaced']} replaced events, {w['n_replaced_offices']} offices)

{table(w)}

Coverage without Yokosuka: {w['coverage'] * 100:.1f}%; no-replacement share {w['no_replacement_share'] * 100:.1f}%.

## Method

Point-in-time: every ranking uses only transactions dated before the termination. The tool ranking is
`rank_alternatives` in `src/supplier_graph/graph/queries.py`, the same function the app and the agent's
`what_if_remove` tool use; here its inputs (who already did this work for the office, obligations in the service
code) come from FY2022 transactions up to the event, so early events have less history. Hit@5 counts a truth
supplier in the top {res['top_k']}; MRR is the mean reciprocal rank of the best-ranked truth supplier (0 if absent).
Intervals: 95% percentile bootstrap over offices ({N_BOOT} resamples, seed {SEED}).

## Limits

* Co-occurrence, not substitution: the data has no link between a terminated contract and its successor.
* Suppliers are UEIs; a company with several UEIs could look like a different supplier unless they share a parent
  UEI.
* History starts in FY2022, so a long-standing relationship that had no transaction since then is invisible.
* Terminations are mostly for convenience (the buying office's decision), so these are not supplier failures.
"""


if __name__ == "__main__":
    r = run()
    print(json.dumps({k: r[k] for k in ("decision",)}, indent=2))
    print(OUT_MD.read_text().split("## All events")[0])
