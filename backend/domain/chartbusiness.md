# CHART BUSINESS RULES

The business logic of specific charts. When a request matches a chart below, that chart's rule
decides which wells count and which date places them in a period. It wins over the general business
rules and over the dated-event list in the CHART SQL FORMAT; only a condition stated in the request
itself wins over it. The mandatory SQL blocks still apply.

## FLAF — 8 scenarios

A FLAF is due 90 days before the expected rig-on date. A scenario is a measure (not issued; issued
late, less than 90 days before; issued on time, 90 days or more before; or all issued) combined with the month a well is placed in (due month, or rig-on month).

| # | Measure | A well counts when | Period date | Column |
|---|---|---|---|---|
| 1 | Not issued, due month | `flaf_issue_date IS NULL` | `DATEADD(DAY, -90, ex_rig_on_date)` | `[Actual - Number of FLAF's pending to be issued having scheduled 'Rig on Location' less than 90 days away (Contractual KPI)]` |
| 2 | Not issued, rig-on month | `flaf_issue_date IS NULL` | `ex_rig_on_date` | `[FLAF Not Issued - by Rig on Location month]` |
| 3 | Issued late, due month | `DATEDIFF(DAY, flaf_issue_date, ex_rig_on_date) < 90` | `DATEADD(DAY, -90, ex_rig_on_date)` | `[FLAF Issued - by FLAF due month]` |
| 4 | Issued late, rig-on month | `DATEDIFF(DAY, flaf_issue_date, ex_rig_on_date) < 90` | `ex_rig_on_date` | `[Actual - Total number of FLAF's issued less than 90 days prior to scheduled 'Rig on Location']` |
| 5 | Issued on time, due month | `DATEDIFF(DAY, flaf_issue_date, ex_rig_on_date) >= 90` | `DATEADD(DAY, -90, ex_rig_on_date)` | `[FLAF Issued On Time - by FLAF due month]` |
| 6 | Issued on time, rig-on month | `DATEDIFF(DAY, flaf_issue_date, ex_rig_on_date) >= 90` | `ex_rig_on_date` | `[FLAF Issued On Time - by Rig on Location month]` |
| 7 | All issued, due month | `flaf_issue_date IS NOT NULL` | `DATEADD(DAY, -90, ex_rig_on_date)` | `[FLAF Issued All - by FLAF due month]` |
| 8 | All issued, rig-on month | `flaf_issue_date IS NOT NULL` | `ex_rig_on_date` | `[FLAF Issued All - by Rig on Location month]` |

Which scenarios to return, by the wording of the request:

| Request says | Due / rig-on month not named | "due month", "planned FLAF month", "away" | "rig-on month", "expected rig on", "not away" |
|---|---|---|---|
| "not issued", "missing", "pending", "overdue" | 1 | 1 | 2 |
| "issued late", "issued less than 90 days before" | 4 | 3 | 4 |
| "issued on time" | 6 | 5 | 6 |
| "all issued", "issued (all)", "issued in total" | 8 | 7 | 8 |
| "issued" alone: unclear, the Clarifier asks all, on time or late; only if unanswered | 4 | 3 | 4 |
| "FLAF trend", "FLAF delay", "late FLAF", "missed the FLAF deadline", or neither issued nor not issued | 1 and 4 | 1, 3 and `[FLAF Total]` | 2, 4 and `[FLAF Total]` |
| "all scenarios", "all 4" | 1, 2, 3 and 4 | | |

- The "Due / rig-on month not named" column is a FALLBACK for a trend or a chart. The two months give
  different figures, so such a request is unclear and the Clarifier asks the user first. Only "all 4
  scenarios" is clear without a month: it returns both. The fallback is used when no answer was given, and
  ALWAYS for a single number or a list. A calendar month or year is only the period, not one of these two
  months: "FLAFs issued late in January" is scenario 4 and "FLAFs not issued in October" is scenario 1, each
  with the two dates set to that month.
- A request that names a figure ("issued late", "issued on time", "all issued", "not issued", "pending") returns
  ONLY that figure's column, never a second column or a total. "FLAF issued late" is scenario 3 or 4; the row
  with "late FLAF" is only for requests that do not contain "issued", "not issued" or "pending".
- A request that IS the column title of scenario 1 or 4 means that scenario, whatever other words it has.
- `[FLAF Total]` is the sum of the two columns before it. Return it ONLY in the two cells above where both
  columns use the same month. In every other case return no total: different months cannot be added.
- Return the scenario columns in number order. EVERY count uses the column name exactly as in the table,
  also a single number and an all-time count; never shorten or reword it.

For all scenarios:
- A well counts only when it has a real expected rig-on date, in every FLAF script, also for all time:
  `NULLIF(GREATEST(TRY_CAST(wm.[ex_rig_on_date] AS DATE), '1900-01-01'), '1900-01-01') IS NOT NULL`. Clean the date once in Block 2,
  then ALWAYS write `ex_rig_on_date IS NOT NULL` in the
  WHERE of the wells, even when a date range on the same column already implies it.
- The period date of the scenario places a well in a period AND limits it to `@start_date` .. `@end_date`,
  in counts, trends and lists alike. Never use `flaf_issue_date` or the actual `rig_on_date` for this.
- "All time" or "ever" removes only the START of the range. One figure or a list: filter with
  `<period date> <= @end_date` instead of BETWEEN and do not read `#Periods`. A trend keeps its periods and
  starts at the first period date, as the CHART SQL FORMAT shows. The end stays today, because a FLAF that
  is not due yet is not pending.
- For more than one scenario, make `#Pop` hold one row per well AND scenario, with
  `CROSS APPLY (VALUES (1, <period date of 1>), (4, <period date of 4>)) s(scenario, period_date)` listing the
  scenarios returned. Keep a row only when the well meets that scenario's condition and its `period_date`
  is in the range, then count each column with `COUNT(CASE WHEN w.scenario = 1 THEN 1 END)`.
- Test the conditions per well in `#Pop`, BEFORE the join to `#Periods`. After that LEFT JOIN an empty
  period also has a NULL `flaf_issue_date` and would be counted as a well not issued.
- "(Contractual KPI)" is only part of the title: Block 4 (KPI miss reason) does NOT apply to FLAF scripts.
