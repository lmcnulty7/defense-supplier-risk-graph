"""Data-quality gate: today's data passes with no page-level failure, and each rule fires on a synthetic break."""

import copy
from datetime import UTC, datetime, timedelta

import pytest

from supplier_graph import dq


@pytest.fixture(scope="module")
def m():
    return dq.measure()


def _levels(cs):
    return {x.name: x.level for x in cs}


@pytest.mark.data
def test_current_data_has_no_failures(m):
    now = datetime.fromisoformat(m["pulled_at_utc"]) + timedelta(days=1)
    cs = dq.checks(m, now)
    assert [x for x in cs if x.level == "FAIL"] == []
    assert len(cs) >= 20


@pytest.mark.data
def test_rules_fire_on_synthetic_breaks(m):
    now = datetime.fromisoformat(m["pulled_at_utc"]) + timedelta(days=1)
    bad = copy.deepcopy(m)
    bad["rows"]["transactions"] -= 1000  # truncated download
    bad["columns"]["awards_scope"].remove("office_code")  # schema change upstream
    bad["awards"]["null_uei"] = 0.2
    lv = _levels(dq.checks(bad, now))
    assert lv["transactions rows equal the download manifest"] == "FAIL"
    assert lv["awards_scope has the required columns"] == "FAIL"
    assert lv["awards: missing recipient UEI"] == "FAIL"


@pytest.mark.data
def test_staleness_and_drift_levels(m):
    pulled = datetime.fromisoformat(m["pulled_at_utc"])
    stale = dq.checks(m, pulled + timedelta(days=200))
    assert _levels(stale)["days since the USAspending pull"] == "FAIL"
    assert _levels(dq.checks(m, pulled + timedelta(days=200), allow_stale=True))[
        "days since the USAspending pull"] == "WARN"
    assert _levels(dq.checks(m, pulled + timedelta(days=60)))["days since the USAspending pull"] == "WARN"
    base = {"identifier_resolved_share": m["identifier_resolved_share"] - 0.03}
    assert _levels(dq.checks(m, pulled, base))["identifier-resolved share vs previous refresh"] == "WARN"
    assert _levels(dq.checks(m, pulled, dict(m)))["identifier-resolved share vs previous refresh"] == "PASS"
    assert datetime.now(UTC) > pulled  # sanity: the pull is in the past
