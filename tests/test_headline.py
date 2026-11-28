"""reports/HEADLINE.md is current, and the presentation documents agree with it.

Two checks:
* presence: each document quotes the exact headline strings it is responsible for;
* conflicts: in every presentation document, numbers of the kinds that have drifted before (run fractions, AUCs,
  spend, test counts, end-to-end ER rates) must be one of the headline values. A stale number fails the test.
"""

from __future__ import annotations

import importlib.util
import json
import re

import pytest

from supplier_graph.config import REPORTS, ROOT
from supplier_graph.headline import build
from supplier_graph.headline import tests_collected as n_tests_collected

pytestmark = pytest.mark.data

H = {h["key"]: h for h in json.loads((REPORTS / "headline.json").read_text())}
LEARN_MD, LEARN_HTML = "learn/LEARN.md", "learn/index.html"
# learn/ (the private study guide) and scripts/export_public.py are not in the public repo: their checks skip there
PRIVATE = (ROOT / LEARN_MD).exists() and (ROOT / "scripts" / "export_public.py").exists()
private_only = pytest.mark.skipif(not PRIVATE, reason="private study guide (learn/) is not in the public repository")


def _learn(name: str):
    """Import learn/<name>.py (the learning guide's builder and running-example facts; not part of the package)."""
    spec = importlib.util.spec_from_file_location(f"learn_{name}", ROOT / "learn" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

# the termination-likelihood model card
LIKELIHOOD_KEYS = ["lk_features", "lk_split", "lk_n_train", "lk_train_pos", "bt_n", "bt_pos", "lk_base_rate", "top5_k",
                   "auc_gain", "ap_gain", "conv_share", "cluster_share"]
LIKELIHOOD_TABLE = ["auc_model", "auc_size", "auc_prior", "auc_flags", "top5_model", "top5_size", "top5_prior",
                    "top5_flags"]
# the four-line model summary (app Likelihood x impact tab, site slide)
SUMMARY_KEYS = ["lk_split", "top5_model", "lk_base_rate", "top5_size", "top5_flags"]
# texts written after HEADLINE.md existed: every number in them must be a headline value. Exceptions: the random
# ROC-AUC (0.5), the "above 1" threshold of excess_vs_size, "top 5%" and "95% intervals". (The agent tab's
# "about N questions left" is live state from the spend ledger, not a reported result, so it is not listed.)
STRICT = ["docs/model_card_likelihood.md", "app:header", "app:overview", "app:likelihood", "app:about", "site:title",
          "site:alt-backtest", "app:scenario-evidence",
          "site:likelihood-model"]
STRICT_OK = {"0.5", "1", "5", "95"}

DOCS = {
    "README.md": ["n_prime_awards", "total_obligations", "n_suppliers", "auc_flags", "auc_size", "or_sole",
                  "nm_haiku", "nm_guard", "er_v1_correct", "er_blocking_correct", "er_op_absent", "spend",
                  "feed_skill"],
    "FINAL_REPORT.md": ["n_prime_awards", "total_obligations", "n_subawards", "n_suppliers", "n_parents", "n_offices",
                        "n_transactions", "flagged_share", "er_id_pr", "er_syn_pr", "er_v1_correct",
                        "er_blocking_correct", "er_op_absent", "er_op_wrong", "er_op_correct", "neo4j_blast",
                        "auc_flags", "auc_size", "auc_model", "auc_gain", "ap_gain", "or_conc", "or_sole", "or_geo",
                        "cluster_share", "v1_opus", "v1_opus_ref", "v1_haiku", "v1_haiku_fab", "ch_opus",
                        "ch_opus_traps", "ch_haiku", "ch_guard_traps", "ch_notools", "nm_haiku", "nm_guard",
                        "nm_opus", "guard_replay", "judge_blatant", "judge_subtle", "spend", "tests", "feed_skill"],
    "site/index.html": ["n_prime_awards", "n_suppliers", "er_v1_correct", "er_blocking_correct", "neo4j_blast",
                        "v1_opus", "spend", "cost_ratio"],
    "docs/brief.md": ["n_prime_awards", "auc_flags", "auc_size", "nm_guard", "spend"],
    "docs/demo_script.md": ["flagged_share", "offices_sole_source_majority", "n_offices", "nm_haiku", "nm_guard", "spend",
                            "alt_hit5"],
    "docs/INTERVIEW_WALKTHROUGH.md": [k for k in H if k != "tests"],
    "docs/model_card_likelihood.md": ["n_transactions", "feed_gate_p", *LIKELIHOOD_KEYS, *LIKELIHOOD_TABLE],
    # rendered Streamlit text (AppTest), see _app_texts()
    "app:likelihood": SUMMARY_KEYS,
    "app:header": [],
    "app:overview": ["flagged_share", "offices_sole_source_majority", "n_offices", "auc_size", "auc_flags"],
    "app:about": ["n_prime_awards", "n_subawards", "n_suppliers", "pulled", "feed_snapshot", "feed_file", "feed_version",
                  "er_blocking_correct", "er_blocking_wrong", "top5_model", "lk_base_rate", "v1_opus", "v1_opus_ref",
                  "conv_share", "sub_coverage", "cluster_share"],
    "site:title": ["n_prime_awards", "total_obligations", "n_suppliers", "v1_opus", "spend"],
    "site:alt-backtest": ["alt_events", "alt_replaced", "alt_coverage", "alt_hit5", "alt_gain_incumbents",
                          "alt_hit5_wo_cluster", "alt_verdict"],
    "app:scenario-evidence": ["alt_hit5"],
    "site:likelihood-model": SUMMARY_KEYS,
    # the learning guide (learn/LEARN.md; toy-example boxes are skipped, see _text)
    "learn/LEARN.md": [k for k in H if k not in ("feed_file", "feed_snapshot", "tests")],
}
# documents rewritten later in the presentation-readiness plan are enforced once rewritten
PENDING: set[str] = set()
DOCS = {k: v for k, v in DOCS.items() if k not in PENDING}
SCAN = list(DOCS)


_APP: dict[str, str] = {}


def _app_texts() -> dict[str, str]:
    """Render the Streamlit app headless once and return the model descriptions as displayed."""
    if not _APP:
        from streamlit.testing.v1 import AppTest

        def opened(label):  # tabs run lazily: open one, render, return the app and that tab
            at = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=300)
            at.session_state["tab"] = label
            at.run()
            assert not at.exception, at.exception
            return at, next(t for t in at.tabs if t.label == label)
        at, overview = opened("Overview")
        # the three headline facts (the featured-supplier cards below them come from the tested scenario query)
        _APP["app:overview"] = "\n".join(f"{v.value} {w.value} {c.value}" for v, w, c in
                                          zip(overview.subheader[:3], overview.markdown[:3], overview.caption[:3],
                                              strict=True))
        _, outlook = opened("Likelihood x impact")
        _, about = opened("About the data")
        sc_at = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=300)
        sc_at.session_state["tab"] = "What if it fails?"
        sc_at.session_state["scenario"] = ["UTJWTSLMFNG4"]
        sc_at.run()
        assert not sc_at.exception, sc_at.exception
        scen = next(t for t in sc_at.tabs if t.label == "What if it fails?")
        (ev,) = [c.value for c in scen.caption if c.value.startswith("Backtest:")]
        _APP["app:scenario-evidence"] = ev.split(" [Method](")[0]  # the sentence, without the link's URL
        (_APP["app:likelihood"],) = [m.value for m in outlook.markdown if "**What it predicts:**" in m.value]
        # everything in the About tab, including the collapsed feed details
        _APP["app:about"] = "\n".join(m.value for m in about.markdown)
        assert "**Termination likelihood:**" in _APP["app:about"] and "Feed details" in [e.label for e in about.expander]
        # header: title, tagline, small caption (above the tabs)
        _APP["app:header"] = "\n".join([at.title[0].value, at.main.markdown[0].value, at.main.caption[0].value])
    return _APP


def _text(rel: str) -> str:
    if rel.startswith("app:"):
        return _app_texts()[rel]
    if rel.startswith("site:"):
        page = (ROOT / "site" / "index.html").read_text()
        m = re.search(rf'<section class="slide" id="{rel[5:]}">(.*?)</section>', page, flags=re.S)
        assert m, f"site has no slide {rel[5:]!r}"
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(1))).replace("&amp;", "&").replace("&#x27;", "'")
    t = (ROOT / rel).read_text()
    if rel == LEARN_MD:
        t = _learn("build").strip_boxes(t)
    if rel.endswith(".html"):
        t = re.sub(r"<svg.*?</svg>", " ", t, flags=re.S)
        t = re.sub(r"<[^>]+>", " ", t)
        t = re.sub(r"\s+", " ", t)
    return t.replace("&amp;", "&").replace("&#x27;", "'").replace("&quot;", '"')


def _allowed(*keys: str) -> set[str]:
    out: set[str] = set()
    for k in keys:
        for s in (H[k]["text"], *H[k]["alts"]):
            out |= set(re.findall(r"\d[\d,.]*", s))
    return out


def test_headline_file_is_current():
    fresh = {h.key: h.text for h in build(n_tests_collected())}
    assert fresh == {k: v["text"] for k, v in H.items()}, "run `make headline`"


@pytest.mark.parametrize("doc", sorted(DOCS))
def test_document_quotes_headline_numbers(doc):
    if doc == LEARN_MD and not PRIVATE:
        pytest.skip("private study guide (learn/) is not in the public repository")
    text = _text(doc)
    missing = [f"{k} = {H[k]['text']!r}" for k in DOCS[doc] if H[k]["text"] not in text]
    assert not missing, f"{doc} lacks: {missing}"


# denominators that have appeared in results; "38" and "14" (the challenge set before the what-if questions) stay
# listed so an old value like 38/38 or 13/14 is caught as stale
FRACTIONS = {"88": ("v1_opus", "v1_haiku", "v1_haiku_guard"), "38": ("ch_opus", "ch_haiku", "ch_notools"),
             "14": ("ch_opus_traps", "ch_haiku_traps", "ch_guard_traps"), "13": ("v1_opus_ref",),
             "8": ("nm_haiku", "nm_guard", "nm_opus"), "44": ("draft_haiku", "ch_opus", "ch_haiku", "ch_notools"),
             "16": ("ch_opus_traps", "ch_haiku_traps", "ch_guard_traps"), "40": ("judge_blatant",),
             "30": ("judge_subtle", "neo4j_blast")}


@pytest.mark.parametrize("doc", SCAN)
def test_no_stale_numbers(doc):
    if doc == LEARN_MD and not PRIVATE:
        pytest.skip("private study guide (learn/) is not in the public repository")
    text = _text(doc)
    bad = []
    for m in re.finditer(r"(?<![\d/.])(\d{1,2})/(88|38|16|14|13|8|44|40|30)(?![\d/])", text):
        ok = {H[k]["text"] for k in FRACTIONS[m.group(2)]}
        if not any(m.group(0) in s for s in ok) and m.group(0) not in ("13/13", "8/8", "16/16"):
            bad.append(m.group(0))
    for m in re.finditer(r"(?<![\d.])(\d{2,3})\s+(?:passed|tests\b)", text):
        if f"{m.group(1)} tests" != H["tests"]["text"]:
            bad.append(m.group(0))
    for m in re.finditer(r"\$(\d+\.\d\d)\b", text):  # project spend is the only $X.XX over $1 we quote
        if float(m.group(1)) >= 5 and f"${m.group(1)}" != H["spend"]["text"]:
            bad.append(m.group(0))
    aucs = _allowed("auc_flags", "auc_size", "auc_model", "auc_gain", "auc_prior") | {"0.5", "0.563", "0.56", "0.769", "1", "0.85"}
    for m in re.finditer(r"AUC[^.\n]{0,40}?\b(0\.\d{2,3})\b", text):
        if m.group(1) not in aucs:
            bad.append(m.group(0))
    er = _allowed("er_v1_correct", "er_blocking_correct", "er_op_correct", "er_v1_wrong", "er_blocking_wrong",
                  "er_op_wrong", "er_v1_absent", "er_blocking_absent", "er_op_absent")
    for m in re.finditer(r"(\d{1,2}(?:\.\d{1,2})?)%(?=[^.\n]{0,30}(?:correct link|wrong link|false link|renamed))", text):
        if m.group(1) not in er:
            bad.append(m.group(0) + " (ER)")
    assert not bad, f"{doc}: numbers not in reports/HEADLINE.md: {bad}"


NUM = re.compile(r"\d+(?:[.,]\d+)*")


@pytest.mark.parametrize("doc", STRICT)
def test_new_text_numbers_all_from_headline(doc):
    """Every number in the model descriptions is a HEADLINE.md value (or one of the STRICT_OK constants)."""
    allowed = {n for h in H.values() for n in NUM.findall(h["text"])} | STRICT_OK
    text = _text(doc)
    assert len(text) > 120, f"{doc}: text not found"
    bad = sorted({n for n in NUM.findall(text) if n not in allowed})
    assert not bad, f"{doc}: numbers not in reports/HEADLINE.md: {bad}"


# ---------------------------------------------------------------- the learning guide (learn/)

# Numbers in the guide that are not results: thresholds and constants of the code it explains, and model versions.
# Each is named with its source; everything else must be a headline value or a running-example fact.
LEARN_OK = {
    "4": "4-character service code (queries.py)", "12": "12-character UEI; 12-month window (alternatives_backtest.py)",
    "25": "25% thresholds (graph/schema.py)", "50": "50% sole-source threshold (graph/schema.py)",
    "24": "24 data-quality checks (reports/data_quality.md)",
    "45": "freshness warn days (dq.py)", "120": "freshness page days (dq.py)",
    "140": "operating-point grid size (er/holdout.py)", "686": "dropped subawards (reports/graph_summary.json)",
    "93,000": "award and subaward rows, rounded", "5.5": "Claude model version", "1,800": "HHI convention",
    "60": "60 to 100 questions (CLAUDE.md)", "100": "60 to 100 questions (CLAUDE.md)",
    "1.0": "perfect ROC-AUC", "2": "small counts", "3": "small counts",
    "0.9": "'above 0.9' summarizes er_id_pr and er_syn_pr", "10": "$10 original cap; $10M outlook cut (CLAUDE.md, "
    "risk/backtest.py)", "20": "$20 cap (CLAUDE.md rule 4)",
}


def _guide_numbers_text(md: str) -> str:
    t = _learn("build").strip_boxes(md)
    t = t.split("## 10. Glossary", 1)[0]
    t = re.sub(r"`[^`]*`", " ", t)                                     # code, paths and identifiers
    t = re.sub(r"^#+ \d+(?:\.\d+)?\.?", " ", t, flags=re.M)          # heading numbers
    t = re.sub(r"^\s*\d+\. ", " ", t, flags=re.M)                       # ordered-list markers
    t = re.sub(r"\*\*[A-Z]\d\.\*\*", " ", t)                           # question labels R1, U2, ...
    return re.sub(r"(?<=[A-Za-z_@-])\d[\w.,]*", " ", t)               # FY2022, J015, S0707A, Neo4j, Hit@5


@private_only
def test_learning_guide_html_is_current_and_offline():
    build = _learn("build")
    page, r = build.build()
    assert page == (ROOT / LEARN_HTML).read_text(), "run `make learn`"
    assert not r.inline.missing, f"terms without a glossary entry: {r.inline.missing}"
    assert not set(r.gloss) - r.inline.used, f"glossary entries never used: {set(r.gloss) - r.inline.used}"
    assert not r.unknown_diagrams
    for rel in (LEARN_MD, LEARN_HTML):
        assert "\u2014" not in (ROOT / rel).read_text(), f"{rel} has an em dash"
    assert not re.search(r"<script[^>]+src=|<link[^>]+href=|@import|url\(\s*['\"]?https?:", page), "external resource"


@private_only
def test_learning_guide_sections_open_with_one_line():
    md = (ROOT / LEARN_MD).read_text()
    heads = re.findall(r"^(#{2,3}) (\d+(?:\.\d+)?)\.? .*\n\n(.*)$", md, flags=re.M)
    need = [(h, n, first) for h, n, first in heads if (h == "##" and n != "10") or n.startswith("3.")]
    missing = [n for _, n, first in need if not first.startswith("> **In one line:**")]
    assert len(need) >= 26 and not missing, f"sections without an 'In one line' opener: {missing}"


@private_only
def test_learning_guide_code_paths_exist():
    md = (ROOT / LEARN_MD).read_text()
    paths = {p.rstrip("/") for p in re.findall(r"`([\w.][\w./-]*/[\w./-]*|Dockerfile)`", md) if "/" in p or p == "Dockerfile"}
    paths = {p for p in paths if not p.startswith(("http", "data/cache"))}
    missing = sorted(p for p in paths if not (ROOT / p).exists())
    assert len(paths) > 30 and not missing, f"learn/LEARN.md names files that do not exist: {missing}"


@private_only
def test_learning_guide_running_example_matches_data():
    facts = _learn("facts")
    md = facts.normalize((ROOT / LEARN_MD).read_text())
    missing = {k: v for k, v in facts.facts().items() if facts.normalize(v) not in md}
    assert not missing, f"learn/LEARN.md disagrees with the data on Sikorsky: {missing}"


@private_only
def test_learning_guide_numbers_all_sourced():
    """Outside toy boxes, every number in the guide is a headline value, a running-example fact or a named constant."""
    allowed = {n for h in H.values() for n in NUM.findall(h["text"])} | STRICT_OK | set(LEARN_OK)
    allowed |= {n for v in _learn("facts").facts().values() for n in NUM.findall(v)}
    md = (ROOT / LEARN_MD).read_text()
    allowed |= set(re.findall(r"^#{2,3} (\d+(?:\.\d+)?)", md, flags=re.M))  # cross-references to sections
    text = _guide_numbers_text(md)
    bad = sorted({n for n in NUM.findall(text) if n not in allowed})
    assert not bad, f"learn/LEARN.md: numbers not in reports/HEADLINE.md, the facts or LEARN_OK: {bad}"


@private_only
def test_learning_guide_not_exported():
    src = (ROOT / "scripts" / "export_public.py").read_text()
    assert '"learn/"' in src, "add learn/ to EXCLUDE_PREFIXES in scripts/export_public.py"
