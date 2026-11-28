"""Alternatives backtest (docs/alternatives_backtest_protocol.md): shared ordering with the app and agent, no future
leakage, exact random baseline, same-company exclusion, and the committed report is reproducible."""

import itertools
import json

import pandas as pd
import pytest

from supplier_graph.risk import alternatives_backtest as AB


def test_tool_ranking_is_the_apps_function():
    """The backtest scores the same ordering the What-if tab and the agent's what_if_remove tool use."""
    import inspect

    from supplier_graph.graph import queries as Q
    assert AB.rank_alternatives is Q.rank_alternatives
    assert "rank_alternatives(obl, serves)" in inspect.getsource(Q._alternatives)
    assert Q.rank_alternatives({"A": 5.0, "B": 9.0, "C": 1.0}, {"C"}) == ["C", "B", "A"]  # serves first, then money


@pytest.mark.parametrize(("n", "m"), [(1, 1), (4, 1), (6, 2), (7, 3), (9, 1)])
def test_random_expectation_is_exact(n, m):
    """Closed-form random baseline equals brute force over every ordering."""
    perms = list(itertools.permutations(range(n)))
    truth = set(range(m))
    hit1 = hitk = rr = 0.0
    for p in perms:
        best = min(i + 1 for i, x in enumerate(p) if x in truth)
        hit1 += best == 1
        hitk += best <= AB.TOP_K
        rr += 1 / best
    exp = AB.random_expectations(n, m)
    assert exp["hit1"] == pytest.approx(hit1 / len(perms))
    assert exp["hitk"] == pytest.approx(hitk / len(perms))
    assert exp["rr"] == pytest.approx(rr / len(perms))


def _toy() -> pd.DataFrame:
    rows = [  # award, date, act, mod, office, psc, uei, parent, fao
        ("a1", "2023-01-10", None, "0", "O1", "J015", "TERM", "P1", 100.0),
        ("a1", "2023-06-01", "F", "1", "O1", "J015", "TERM", "P1", -50.0),   # termination
        ("a2", "2022-05-01", None, "0", "O1", "J015", "INC", None, 30.0),     # already serves O1 in J015
        ("a3", "2022-07-01", None, "0", "O9", "J015", "BIG", None, 900.0),    # national leader, not at O1
        ("a4", "2023-03-01", None, "0", "O1", "J015", "SIB", "P1", 10.0),     # same parent as TERM: excluded
        ("a5", "2023-08-01", None, "0", "O1", "J015", "INC", None, 20.0),     # first new award after: truth INC
        ("a6", "2023-08-01", None, "0", "O1", "J015", "SIB", "P1", 20.0),     # same company: not a replacement
    ]
    t = pd.DataFrame(rows, columns=["award", "action_date", "act", "mod", "office", "psc", "uei", "parent", "fao"])
    t["date"] = pd.to_datetime(t["action_date"])
    return t


def test_toy_event_truth_and_rankings():
    t = _toy()
    (ev,) = AB.events(t)
    assert (ev.office, ev.psc, ev.uei, ev.date.date().isoformat()) == ("O1", "J015", "TERM", "2023-06-01")
    assert ev.truth == ["INC"]  # the sibling under the same parent is not a replacement
    r = AB.rankings(t, ev)
    assert r["tool"] == ["INC", "BIG"]  # serves the office first; TERM and its sibling excluded
    assert r["national"] == ["BIG", "INC"]
    assert "SIB" not in r["incumbents"] and "TERM" not in r["incumbents"]


def test_no_future_leakage():
    """Adding transactions dated after the termination never changes the rankings for that event."""
    t = _toy()
    (ev,) = AB.events(t)
    before = AB.rankings(t, ev)
    future = pd.DataFrame([("z1", "2023-07-01", None, "0", "O1", "J015", "NEWCO", None, 1e9),
                           ("z2", "2023-06-01", None, "0", "O1", "J015", "SAMEDAY", None, 1e9)],
                          columns=t.columns[:-1])
    future["date"] = pd.to_datetime(future["action_date"])
    assert AB.rankings(pd.concat([t, future], ignore_index=True), ev) == before


@pytest.mark.data
def test_committed_report_reproduces():
    """`make alt-backtest` on the cached transactions gives the committed numbers (and the headline keys)."""
    from supplier_graph.config import REPORTS
    from supplier_graph.headline import load
    committed = json.loads((REPORTS / "alternatives_backtest.json").read_text())
    t = AB.load_transactions()
    scored = AB.score_events(t, AB.events(t))
    fresh = AB.summarize(scored)
    for k in ("n_events", "n_replaced", "coverage", "metrics"):
        assert fresh[k] == committed["all"][k], k
    assert committed["decision"]["useful"] == AB.decide(fresh, AB.summarize(
        scored[~scored["office"].isin(AB.CLUSTER_OFFICES)].reset_index(drop=True)))["useful"]
    h = load()
    assert h["alt_events"] == str(committed["all"]["n_events"])
    assert h["alt_verdict"] == ("useful" if committed["decision"]["useful"] else "not useful")


@pytest.mark.parametrize("parent", [None, "P1"])
def test_what_if_family_rule_matches_backtest(parent):
    """The What-if tab's corporate-family exclusion is the backtest's same_company rule, case by case."""
    from supplier_graph.graph.queries import corporate_family
    ev = AB.Event("OFF", "J015", "U1", parent, pd.Timestamp("2024-01-01"))
    cands = {"U1": parent, "P1": None, "S1": "P1", "S2": "U1", "X1": None, "X2": "P9"}
    excluded = corporate_family({"U1"}, cands)
    for uei, par in cands.items():
        assert (uei in excluded) == AB.same_company(ev, uei, par), uei
