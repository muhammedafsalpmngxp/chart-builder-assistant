# CHART BUSINESS RULES

The business logic of specific charts. When a request matches a chart below, that chart's rule
decides which wells count and which date places them in a period. It wins over the general business
rules and over the dated-event list in the CHART SQL FORMAT; only a condition stated in the request
itself wins over it. The mandatory SQL blocks still apply.

## FLAF — 4 scenarios

A FLAF is due 90 days before the expected rig-on date. A scenario is a measure (not issued, or issued
less than 90 days before) combined with the month a well is placed in (due month, or rig-on month).

| # | Measure | A well counts when | Period date | Column |
|---|---|---|---|---|
| 1 | Not issued, due month | `flaf_issue_date IS NULL` | `DATEADD(DAY, -90, ex_rig_on_date)` | `[Actual - Number of FLAF's pending to be issued having scheduled 'Rig on Location' less than 90 days away (Contractual KPI)]` |
| 2 | Not issued, rig-on month | `flaf_issue_date IS NULL` | `ex_rig_on_date` | `[FLAF Not Issued - by Rig on Location month]` |
| 3 | Issued, due month | `DATEDIFF(DAY, flaf_issue_date, ex_rig_on_date) < 90` | `DATEADD(DAY, -90, ex_rig_on_date)` | `[FLAF Issued - by FLAF due month]` |
| 4 | Issued, rig-on month | `DATEDIFF(DAY, flaf_issue_date, ex_rig_on_date) < 90` | `ex_rig_on_date` | `[Actual - Total number of FLAF's issued less than 90 days prior to scheduled 'Rig on Location']` |

Which scenarios to return, by the wording of the request:

| Request says | No month named | "due month", "planned FLAF month", "away" | "rig-on month", "expected rig on", "not away" |
|---|---|---|---|
| "not issued", "missing", "pending", "overdue" | 1 | 1 | 2 |
| "issued", "issue trend", "issued late" | 4 | 3 | 4 |
| "FLAF trend", "FLAF delay", "late FLAF", "missed the FLAF deadline", or neither issued nor not issued | 1 and 4 | 1, 3 and `[FLAF Total]` | 2, 4 and `[FLAF Total]` |
| "all scenarios", "all 4" | 1, 2, 3 and 4 | | |

- A request that IS the column title of scenario 1 or 4 means that scenario, whatever other words it has.
- `[FLAF Total]` is the sum of the two columns before it. Return it ONLY in the two cells above where both
  columns use the same month. In every other case return no total: different months cannot be added.
- Return the scenario columns in number order. EVERY count uses the column name exactly as in the table,
  also a single number and an all-time count; never shorten or reword it.

For all scenarios:
- A well counts only when it has a real expected rig-on date, in every FLAF script, also for all time:
  `NULLIF(TRY_CAST(wm.[ex_rig_on_date] AS DATE), '19000101') IS NOT NULL`. Clean the date once in Block 2
  with this `NULLIF` form (not the `CASE` form), then ALWAYS write `ex_rig_on_date IS NOT NULL` in the
  WHERE of the wells, even when a date range on the same column already implies it.
- The period date of the scenario places a well in a period AND limits it to `@start_date` .. `@end_date`,
  in counts, trends and lists alike. Never use `flaf_issue_date` or the actual `rig_on_date` for this.
- "All time" or "ever" removes only the START of the range: filter with `<period date> <= @end_date`
  instead of BETWEEN and do not read `#Periods`. The end stays today, because a FLAF that is not due yet
  is not pending.
- For more than one scenario, make `#Pop` hold one row per well AND scenario, with
  `CROSS APPLY (VALUES (1, <period date of 1>), (4, <period date of 4>)) s(scenario, period_date)` listing the
  scenarios returned. Keep a row only when the well meets that scenario's condition and its `period_date`
  is in the range, then count each column with `COUNT(CASE WHEN w.scenario = 1 THEN 1 END)`.
- Test the conditions per well in `#Pop`, BEFORE the join to `#Periods`. After that LEFT JOIN an empty
  period also has a NULL `flaf_issue_date` and would be counted as a well not issued.
- "(Contractual KPI)" is only part of the title: Block 4 (KPI miss reason) does NOT apply to FLAF scripts.
