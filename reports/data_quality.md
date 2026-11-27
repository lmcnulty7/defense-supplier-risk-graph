# Data quality

Checked 2026-11-27T09:42:14+00:00 by `make dq` on the pull of 2026-11-18.
**24 pass, 0 warn, 0 fail.** FAIL would page someone (the refresh must not reach the
app); WARN is for the next working day. Rules: `src/supplier_graph/dq.py`.

| group | check | value | rule | level |
|---|---|---|---|---|
| integrity | cached files match recorded SHA-256 | 0 | 0 problems | **PASS** |
| integrity | awards rows equal the download manifest | 57596 | = 57,596 | **PASS** |
| integrity | subawards rows equal the download manifest | 35842 | = 35,842 | **PASS** |
| integrity | transactions rows equal the download manifest | 187320 | = 187,320 | **PASS** |
| schema | awards_scope has the required columns | none missing | all present | **PASS** |
| schema | subawards_scope has the required columns | none missing | all present | **PASS** |
| schema | transactions has the required columns | none missing | all present | **PASS** |
| completeness | awards: duplicate award IDs | 0 | 0 | **PASS** |
| completeness | awards: missing recipient UEI | 0.0 | <= 1% | **PASS** |
| completeness | awards: unresolved supplier | 0.0 | <= 1% | **PASS** |
| completeness | awards: missing awarding office | 0.0 | <= 1% | **PASS** |
| completeness | awards: missing service code | 0.0 | <= 0% | **PASS** |
| completeness | awards: missing place-of-performance country | 0.0678 | <= 10% | **PASS** |
| completeness | transactions: missing UEI | 0.0 | <= 1% | **PASS** |
| completeness | transactions: missing office | 0.0 | <= 1% | **PASS** |
| completeness | transactions: missing service code | 0.0 | <= 1% | **PASS** |
| scope | awards outside PSC category J | 0.0 | 0 | **PASS** |
| scope | awards with negative obligations after flooring | 0 | 0 | **PASS** |
| scope | subawards whose prime award is out of scope (dropped) | 0.0191 | <= 5% | **PASS** |
| resolution | subawards: unresolved supplier | 0.0 | <= 5% | **PASS** |
| resolution | subawards: prime award missing from the graph | 0 | 0 | **PASS** |
| resolution | records resolved by identifier (UEI or CAGE) | 1.0 | >= 95% | **PASS** |
| drift | identifier-resolved share vs previous refresh | no baseline | first refresh | **PASS** |
| freshness | days since the USAspending pull | 9 | warn > 45, page > 120 | **PASS** |

Limits: one snapshot so far, so drift compares a refresh with the previous committed report; thresholds come from
what the pipeline needs (complete identifiers, the PSC J scope, full downloads), not from a history of incidents.
