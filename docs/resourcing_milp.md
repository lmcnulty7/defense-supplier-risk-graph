# Re-sourcing after a supplier failure: a MILP sketch (design only)

*Design document; no code. Portfolio project on public data; fictional customer; not used by, endorsed by, or built
for the DoD or any company.*

**Question it would answer.** A supplier fails. Its work at each office has to go somewhere. Which alternative
suppliers should pick up which work, so that coverage is restored quickly, cost stays in bounds and the office does
not swap one single point of failure for another?

The *What if it fails?* tab already produces the inputs that exist in public data: for each affected office and
4-character service code, the dollars at stake and a ranked list of alternatives. The alternatives backtest
(`reports/alternatives_backtest.md`) checks that ranking against who actually got the next award. An optimizer would
turn the ranked lists into an assignment.

## Formulation
**Sets.** Demand lines *d* = (office, service code) left by the failed supplier(s); candidate suppliers *s* in
*A(d)*, the alternatives for *d* (top *k* from the scenario).

**Data.** *q_d* dollars of work on line *d*; *c_ds* expected cost of *s* doing *d*; *f_ds* one-time cost to start
(new contract action, onboarding); *K_s* spare capacity of *s*; *L_ds* lead time; *Q_ds* = 1 if *s* is qualified for
*d*; *u* the largest share of one office's line any single supplier may take; *T* the deadline.

**Variables.** *x_ds* in [0, 1] share of line *d* assigned to *s*; *y_ds* in {0, 1} whether *s* is used on *d*;
*m_d* >= 0 uncovered share of *d* (allowed, but expensive).

**Objective.** minimize sum_d,s *q_d c_ds x_ds* + sum_d,s *f_ds y_ds* + *M* sum_d *q_d m_d*

**Constraints.**
* Coverage: sum_s *x_ds* + *m_d* = 1 for every *d*.
* Linking: *x_ds* <= *y_ds*.
* Qualification: *y_ds* <= *Q_ds*.
* Lead time: *L_ds y_ds* <= *T*.
* Capacity: sum_d *q_d x_ds* <= *K_s* for every *s*.
* Concentration (no new single point of failure): *x_ds* <= *u*, and optionally at least two suppliers on any line
  above a dollar threshold.
* Policy, where they apply: small-business shares, competition requirements, existing contract vehicles.

Size is small: tens of lines times a top-*k* of 5 to 20 candidates, solved in well under a second by CBC (PuLP) or
OR-Tools. The hard part is the data, not the solver.

## What public data provides, and what it lacks
| Input | From USAspending in this project | Missing (needs the customer) |
|---|---|---|
| Demand *q_d* | the failed supplier's obligations per office and service code | the forward requirement, not past spending |
| Candidates *A(d)* | suppliers with awards in the same code, ranked (backtested) | approved-source lists, OEM data rights |
| Qualification *Q_ds* | proxy only: already serves the office in that code | certifications, depot approvals, clearances, first-article results |
| Capacity *K_s* | proxy only: past obligations (scale, not spare capacity) | current workload, labor, facility capacity |
| Cost *c_ds*, start cost *f_ds* | none (obligations are not prices) | rates, contract terms, transition costs |
| Lead time *L_ds* | none | procurement and qualification lead times |
| Concentration *u* | can be set from the office's current concentration (Office view HHI) | the program office's own risk tolerance |

## Why it stays a sketch here
With proxies for qualification and capacity and no costs or lead times, an optimizer would mostly re-sort the ranked
list and present the result with false precision. Built on the customer's approved-source lists, capacity and
lead-time data, the same formulation becomes useful. The test would mirror the alternatives backtest: replay past
terminations and check how often the optimizer's assignment matches what the office actually did, and at what cost.
