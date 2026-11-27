# Alternatives backtest: does "who else does this work" predict who actually replaces a supplier?

Generated 2026-11-27T09:04:49.063591+00:00 by `make alt-backtest` from cached USAspending transactions. Protocol (fixed
before scoring): [`docs/alternatives_backtest_protocol.md`](../docs/alternatives_backtest_protocol.md). Portfolio
project on public data; fictional customer; not used by, endorsed by, or built for the DoD or any company.

## Bottom line

**Useful** by the protocol's rule: Hit@5 beats random and the national leaders, with paired 95% intervals above zero, with and without the Yokosuka office.

* **Events:** 386 terminations (office, 4-character PSC, supplier) from FY2022 to FY2024 at
  173 offices. 264 (68.4%) saw a new award for the same work
  from the same office to a different company within 12 months; 31.6% saw none.
  By termination year (replaced/events): FY2022: 93/144, FY2023: 78/119, FY2024: 93/123.
* **Coverage:** in 68.2% of replaced events the replacement had awards in that service code
  before the termination, so any ranking could find it; the rest were new to that work.
* **Ranking:** tool Hit@5 37.5% [28.8%, 45.1%] vs national leaders 9.1% [4.8%, 13.6%], office incumbents
  28.8% [21.0%, 35.3%], random 2.0% [1.3%, 2.8%].
* **Caveat:** a "replacement" here is the office's next award for the same work, not proven substitution; offices
  that buy from many suppliers routinely inflate every method's hit rate equally.

## All events (264 replaced events, 114 offices)

| method | Hit@1 | Hit@5 | MRR |
|---|---|---|---|
| Tool ranking (serves office first, then PSC obligations) | 17.1% [11.5%, 23.0%] | 37.5% [28.8%, 45.1%] | 0.264 [0.206, 0.319] |
| National PSC leaders | 4.5% [1.5%, 8.1%] | 9.1% [4.8%, 13.6%] | 0.086 [0.052, 0.121] |
| Office incumbents (any PSC) | 11.7% [7.0%, 16.2%] | 28.8% [21.0%, 35.3%] | 0.204 [0.152, 0.249] |
| Random order of the tool's candidates (expected) | 0.4% [0.3%, 0.6%] | 2.0% [1.3%, 2.8%] | 0.021 [0.015, 0.028] |

Paired difference, tool minus baseline (office-bootstrap 95% interval):

| baseline | Hit@1 | Hit@5 | MRR |
|---|---|---|---|
| National PSC leaders | +12.5 pts [+7.3 pts, +18.4 pts] | +28.4 pts [+20.4 pts, +35.8 pts] | +0.178 [+0.130, +0.228] |
| Office incumbents (any PSC) | +5.3 pts [+0.4 pts, +10.4 pts] | +8.7 pts [+2.7 pts, +15.1 pts] | +0.059 [+0.021, +0.100] |
| Random order of the tool's candidates (expected) | +16.6 pts [+11.1 pts, +22.6 pts] | +35.5 pts [+27.2 pts, +42.8 pts] | +0.243 [+0.187, +0.299] |

## Without the Yokosuka office (246 replaced events, 112 offices)

| method | Hit@1 | Hit@5 | MRR |
|---|---|---|---|
| Tool ranking (serves office first, then PSC obligations) | 17.1% [11.4%, 23.3%] | 35.4% [27.6%, 43.5%] | 0.258 [0.203, 0.320] |
| National PSC leaders | 4.5% [1.3%, 8.4%] | 8.5% [4.1%, 13.2%] | 0.084 [0.049, 0.122] |
| Office incumbents (any PSC) | 11.0% [6.7%, 16.1%] | 27.2% [19.8%, 34.1%] | 0.192 [0.142, 0.241] |
| Random order of the tool's candidates (expected) | 0.3% [0.2%, 0.4%] | 1.7% [1.3%, 2.1%] | 0.018 [0.015, 0.022] |

Paired difference, tool minus baseline (office-bootstrap 95% interval):

| baseline | Hit@1 | Hit@5 | MRR |
|---|---|---|---|
| National PSC leaders | +12.6 pts [+7.2 pts, +18.7 pts] | +26.8 pts [+19.5 pts, +34.5 pts] | +0.174 [+0.126, +0.229] |
| Office incumbents (any PSC) | +6.1 pts [+1.1 pts, +11.8 pts] | +8.1 pts [+2.1 pts, +15.2 pts] | +0.067 [+0.029, +0.113] |
| Random order of the tool's candidates (expected) | +16.7 pts [+11.1 pts, +22.9 pts] | +33.7 pts [+26.0 pts, +41.6 pts] | +0.240 [+0.185, +0.301] |

Coverage without Yokosuka: 66.7%; no-replacement share 33.1%.

## Method

Point-in-time: every ranking uses only transactions dated before the termination. The tool ranking is
`rank_alternatives` in `src/supplier_graph/graph/queries.py`, the same function the app and the agent's
`what_if_remove` tool use; here its inputs (who already did this work for the office, obligations in the service
code) come from FY2022 transactions up to the event, so early events have less history. Hit@5 counts a truth
supplier in the top 5; MRR is the mean reciprocal rank of the best-ranked truth supplier (0 if absent).
Intervals: 95% percentile bootstrap over offices (2000 resamples, seed 20261127).

## Limits

* Co-occurrence, not substitution: the data has no link between a terminated contract and its successor.
* Suppliers are UEIs; a company with several UEIs could look like a different supplier unless they share a parent
  UEI.
* History starts in FY2022, so a long-standing relationship that had no transaction since then is invisible.
* Terminations are mostly for convenience (the buying office's decision), so these are not supplier failures.
