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

## Due wells and backlog — 5 figures

Every drilled well is in exactly ONE group per period: the first group below whose condition it meets.

| Group | Name | A well is in it when |
|---|---|---|
| 1 | FLAF | it is eligible and `DATEDIFF(DAY, flaf_issue_date, rig_on_date) < 90` |
| 2 | SCR | it is eligible and `DATEDIFF(DAY, scr_date, rig_on_date) < 90` |
| 3 | Out of KPI date | `DATEADD(DAY, <allowed days>, latest_complete_date) > p.period_end` |
| 4 | Issues to be resolved by PDO | `f_issues = 1` (Block 4) |
| 5 | Suspended | `f_susp = 1` (Block 4) |
| 6 | Due | none of the above |

| # | Figure | Request says | A well counts when | Column |
|---|---|---|---|---|
| 1 | Total drilled | "drilled wells", "total drilled" | any group | `[Total_Drilled_Wells]` |
| 2 | Plan due | "due wells", "plan due well(s)" | group 6 | `[Plan_Due_Wells]` |
| 3 | Not due | "not due wells" | groups 1 to 4 | `[Actual - Not Due Wells]` |
| 4 | Due wells completed | "due wells completed", "actual due wells" | group 6 and `eng_completion_date BETWEEN @start_date AND p.period_end` | `[Actual_Due_Wells_Completed]` |
| 5 | Backlog | "backlog", "backlog wells" | figure 2 minus figure 4 | `[Backlog Wells]` |

Backlog ALWAYS returns the three columns 2, 4 and 5, also per cluster or for all time.

- **Drilled in a period**: `rig_off_date BETWEEN @start_date AND p.period_end`, or `rig_off_date < @start_date`
  when `eng_completion_date` is NULL or `>= @start_date`.
- **Eligible** (groups 1 and 2 only): has a `rig_on_date`; not completed by `p.period_end`; `lift_type` (the name of
  its well type) is not `PI` or `POLYMER INJECTION`; `kpi_miss_reason` is not like `%Scope Change%`; `well_name` and
  `well_location` are not like `%WSW%`. A NULL in any of these four keeps it eligible.
- **latest_complete_date**: the latest of `rig_off_date`, `hoist_off_date` and `wellpad_handover_date`.
- **Allowed days**: 80 when `non_standard = 1`; otherwise 4 when `ipm` is filled (`ipm_blank = 0`); otherwise
  2 when `ipm` is NULL, blank or 0 (`ipm_blank = 1`) and `conventional = 1`; otherwise never in group 3.
- `f_issues` and `f_susp` use the Block 4 patterns, computed in `#Ranked` with the other flags, one row per well and
  period: correct without a separate Block 4 `CROSS APPLY`.
- **Completed** (`is_completed`) is only the date condition of figure 4: never add `cluster_code IS NOT NULL`.
- Use the ACTUAL `rig_on_date`. Only the FLAF scenarios above use `ex_rig_on_date`.
- ALWAYS counted per period from `#Periods`, backlog too. Each period is a running total from `@start_date`, also in a
  trend. Due, not due and backlog may go DOWN, because a well can change group.
- Return the count, with the exact column name. Only when the request asks for a list: the wells of that figure from
  `#Ranked` with `@mode` 'total'; a backlog well is group 6 with `is_completed = 0`.
- "All time" or "ever" removes only the `@start_date` conditions.
- "Drilled but not completed" and "rig off but not completed" are NOT these figures: they are outstanding
  work, `rig_off_date` filled and `eng_completion_date` NULL, with no groups.
- For those two, return the count; a list only when the request asks for one ("list", "which wells").

## Rigs — 4 figures

These rules are ONLY for a request that counts rigs. A request about wells ("which rig is on well X", "wells per
rig", "wells with rig on", "waiting for a rig") does not use them: there the rig of a well is `rig_id` on
`well.well_master`, and "rig on" and "rig off" are the dates of the well.

Each figure is the DISTINCT `rig_id` per period of `#Periods`, with `period_start`. `@mode` stays 'total' unless the
request says trend, monthly or another period.

| # | Figure | Request says | A rig counts when | Column |
|---|---|---|---|---|
| 1 | Rigs now | "rigs now", "active rigs", "rigs working" | Actual: `rig_on_date <= p.period_end`, `rig_off_date` NULL or `> p.period_end` | `[Rig_Count]` |
| 2 | Active in the period | "rigs active in" a period | Actual: `rig_on_date <= p.period_end`, `COALESCE(rig_off_date, @end_date) >= p.period_start` | `[Active_In_Period_Count]` |
| 3 | Assigned | "assigned rigs", "planned rigs" | Plan: window start `<= p.period_end`, window end `>= p.period_start` | `[Assigned_Count]` |
| 4 | Without the required buffer | "rigs without buffer" | Newest load: fewer than 3 of its next 3 wells have the location complete | `[Rigs_Without_Buffer]` |

"Count of rigs", "how many rigs", "rig count": figures 1, 2 and 3 together. "All registered rigs", "list the rigs":
none of these, but the rows of `well.rig`.

- **Actual and Plan** always leave out rows with a blank `well_id`: such a row would give the rig a wrong cluster. Leaving out
  rows with no `rig_id` or no start date is correct too.
- **Actual**: `well.well_progress`, the newest row per `well_id` (`time_stamp` DESC, `row_id` DESC), taken
  FIRST; its `rig_id` and rig dates are tested after. Never limit `time_stamp` by `@end_date`: the rig dates in the
  newest row already hold the history, and the weekly records only start in June 2026, so a past month would lose rigs.
- **Plan**: `dsq.drilling_sequence`, the newest row per `well_id` and `operation_short`, both trimmed and a blank one as NULL (`week_number`,
  `load_timestamp`, `id` DESC). The window is `earl_start_date` to `earl_end_date`; the end is the start when it is
  NULL or earlier.
- **Newest load**: all rows of `dsq.drilling_sequence` with the latest `week_number <= p.period_end`. Join
  `well.well_master` (this already drops a blank `well_id`), `cluster_code IS NOT NULL`; leave out rows with no `earl_start_date` and a `well_name` that is
  NULL or like `%RIG MOVE%` or `%MAINTENANC%`. One row per rig and well: earliest start, latest window end.
- **Not reached**: `rig_on_date` NULL or `> p.period_end`. **Location complete**: `location_prep_progress >= 1`.
- **Current well**: the rig is on it at the period end, by the dates of `well.well_master`, or it is not reached and
  the period end is inside its plan; the latest plan start wins. The rig is the `rig_id` of the plan row: do not
  compare it with another `rig_id`. No current well: the rig is not counted.
- **Next 3 wells**: not reached, plan start on or after that of the current well, `flaf_issue_date` NULL or >= 90
  days before the plan start, `scr_date` NULL or >= 60 days before it; by plan start, then `well_id`. Fewer than 3 such
  wells counts too.
- **One cluster or plant**: a rig belongs to the cluster of ONE well, its newest in the period (figures 1 to 3) or its
  current well (figure 4). Choose that well first, then put Block 3 in the `ON` of the last join, never earlier.
- `time_stamp`, `load_timestamp` and `week_number` only order the records: read them raw. Block 2 cleans the other
  dates, after the newest row is taken: that is correct.
- These figures may go up or down. The completed-well definition and Block 4 do NOT apply.
