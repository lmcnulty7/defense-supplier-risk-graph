# Protocol: does the "who else does this work" ranking predict who actually replaces a supplier?

*Written and committed before any scoring code or result exists (2026-11-27). Changes after results are listed at the
bottom with reasons. Portfolio project on public data; fictional customer; not used by, endorsed by, or built for
the DoD or any company.*

## Question
The app's *What if it fails?* tab and the agent's `what_if_remove` tool rank alternative suppliers for each affected
office: suppliers with DoD awards in the same 4-character service code (PSC), those already doing that work for the
office first, then by obligations in those codes (`_alternatives` in `src/supplier_graph/graph/queries.py`). When a
supplier's contract was actually ended, did the office's next award for the same work go to a supplier this ranking
put near the top?

## Data
USAspending contract transactions, DoD, PSC category J, FY2022-FY2025 (`data/cache/usaspending_tx/`, 187,320 rows,
cached with request parameters and hashes; `make pull-tx`). Suppliers are identified by recipient UEI; "the same
company" means the same UEI or the same parent UEI.

## Events (the label is a metadata rule; nothing is hand-labelled)
* **Termination:** a transaction with action type E (default), F (convenience), X (cause) or N (legal cancellation).
* **Event unit:** one (awarding office, 4-character PSC, terminated supplier UEI). Its date `d` is the first such
  termination action for that triple. Repeated terminations of the same supplier by the same office for the same work
  collapse into one event, so one busy office cannot dominate through volume.
* **Window:** `d` on or before 2024-09-30, so every event has a full 12 months of follow-up inside the data
  (which ends 2025-09-30).
* **Truth (replacement):** the first new award (a transaction with modification number `0`) from the same office and
  PSC, to a supplier that is neither the terminated UEI nor shares its parent UEI, dated after `d` and within 365
  days. If several qualifying suppliers receive awards on that first date, all of them count as truth.
* **No replacement found:** no qualifying award in the window. Reported as a rate; excluded from ranking metrics.
* **Disclosed limit:** this is co-occurrence, not proven substitution. Offices that buy the same service from many
  suppliers routinely will show "replacements" that are just their next ordinary award.

## Rankings compared (all point-in-time: only transactions dated before `d`)
* **Tool ranking:** candidates are suppliers (excluding the terminated company) with awards in the event's PSC before
  `d`. Rank: those with such awards from the event's office first, then by their obligations in that PSC, ties by
  UEI. The ordering is the same function the app and agent use (shared code), applied to point-in-time inputs.
* **National PSC leaders:** the same candidates ranked by obligations in that PSC only (ignoring the office).
* **Office incumbents:** suppliers with awards of any PSC from the office before `d`, ranked by obligations there.
* **Random:** the expected value of each metric for a uniformly random order of the tool's candidate pool (exact,
  not simulated).

Obligations are positive sums per award of `federal_action_obligation` before `d`, summed per supplier.

## Metrics
On events with a replacement:
* **Coverage:** share whose truth supplier is in the tool's candidate pool at all (had awards in that PSC before `d`).
  A supplier new to the PSC cannot be ranked by any method here; that is a limit of the approach, reported as is.
* **Hit@1, Hit@5:** share where a truth supplier is ranked first / in the top five (a miss if not in the list).
* **MRR:** mean of 1 / rank of the best-ranked truth supplier (0 if absent).

Uncertainty: 95% intervals from a bootstrap that resamples offices (events within an office are correlated), 2,000
resamples, fixed seed. The comparison that matters is the paired difference *tool minus each baseline*, with its own
office-bootstrap interval.

Every metric is reported for all events and **without the Yokosuka office** (`CLUSTER_OFFICES` in
`src/supplier_graph/risk/backtest.py`), which supplies 17%-38% of each year's terminations.

## Decision rules (fixed now)
* The ranking is called *useful* if its Hit@5 beats random and the national-leaders baseline with paired 95%
  intervals excluding zero, with and without Yokosuka.
* If it does not beat a baseline, that is the result: it goes in the report, the app caveat and the interview
  materials unchanged. No re-tuning of the ranking after seeing results.
* Thresholds, window and definitions above do not change after results. Any change must be listed below with the
  reason, and the original definition is still reported.

## Outputs
`make alt-backtest` -> `reports/alternatives_backtest.json` and `.md`; headline keys in `reports/HEADLINE.md`; tests
in `tests/test_alternatives_backtest.py` (shared ordering function, no future leakage, metric arithmetic).

## Changes after results
(none yet)
