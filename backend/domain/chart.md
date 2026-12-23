# CHART SQL FORMAT — MANDATORY IN EVERY SCRIPT

Every script is assembled from the four blocks below. They are the required format, not examples:
include every block that applies and copy it exactly as written (same names, types, order and
conditions), changing only what its notes allow.

| Block | Include it |
|---|---|
| 1. Header and periods | **ALWAYS** — every script, even when the request names no period |
| 2. Clean dates | whenever the script reads a date column (shows, filters, compares or calculates it) |
| 3. Cluster and plant filter | whenever the rows carry a `cluster_code`, directly or through a declared FK |
| 4. KPI miss reason | whenever the request is about missed KPIs, miss reasons, issues or suspended wells |

- The only exception is the fixed "Ready for your request" script for a message that asks for no data.
- These blocks and the default period below are part of the format, so the rule against adding
  filters the user did not ask for does not apply to them. It still applies to everything else.
- Where the request itself states a different default, condition or text pattern, the request wins.

## Block 1 — Header and periods (ALWAYS)

```sql
-- <short title of what the script returns>

DECLARE @start_date DATE = DATEFROMPARTS(YEAR(GETDATE()), 1, 1);
DECLARE @end_date   DATE = CAST(GETDATE() AS DATE);
DECLARE @cluster    NVARCHAR(500) = NULL;
DECLARE @plant      NVARCHAR(500) = NULL;
DECLARE @mode       VARCHAR(10) = 'total';

SET NOCOUNT ON;

DROP TABLE IF EXISTS #Periods;

SET @mode = LOWER(LTRIM(RTRIM(@mode)));

SELECT seq, CAST(period_label AS NVARCHAR(100)) AS period_label,
       CASE WHEN period_end > @end_date THEN @end_date ELSE period_end END AS period_end
INTO #Periods
FROM (
    SELECT seq, period_label, period_end
    FROM [AlTasnimBI].[dbo].[fn_GetPeriods](
             CASE @mode WHEN 'monthly'   THEN DATETRUNC(MONTH, @start_date)
                        WHEN 'quarterly' THEN DATETRUNC(QUARTER, @start_date)
                        WHEN 'yearly'    THEN DATETRUNC(YEAR, @start_date)
                        ELSE @start_date END, @end_date, @mode)
    WHERE @mode IN ('weekly', 'monthly', 'quarterly', 'yearly')
    UNION ALL
    SELECT 1, 'Total', @end_date
    WHERE @mode = 'total'
) x
OPTION (MAXRECURSION 1000);
```

What may change:
- `@start_date` defaults to 1 January of the current year and `@end_date` to today. Write both exactly
  as above, never as a fixed date such as `'2026-01-01'`. "This year", "each month", "trend" or no
  period at all: keep both defaults.
- Replace a date ONLY when the request itself names a different one, and only the side it names:
  "since 2024" changes `@start_date` alone, "up to 30 June" changes `@end_date` alone.
- A named period changes BOTH dates, to its first and its last day, as in this table. No year named means
  this year. Only "this month", "this quarter" and "this year" end today.

  | Request says | `@start_date` | `@end_date` |
  |---|---|---|
  | "in March" | `DATEFROMPARTS(YEAR(GETDATE()), 3, 1)` | `EOMONTH(DATEFROMPARTS(YEAR(GETDATE()), 3, 1))` |
  | "in Q2" | `DATEFROMPARTS(YEAR(GETDATE()), 4, 1)` | `DATEFROMPARTS(YEAR(GETDATE()), 6, 30)` |
  | "this month" | `DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1)` | `CAST(GETDATE() AS DATE)` |
  | "last month" | `DATEADD(DAY, 1, EOMONTH(GETDATE(), -2))` | `EOMONTH(GETDATE(), -1)` |
  | "last year" | `DATEFROMPARTS(YEAR(GETDATE()) - 1, 1, 1)` | `DATEFROMPARTS(YEAR(GETDATE()) - 1, 12, 31)` |
  | "in 2025" | `DATEFROMPARTS(2025, 1, 1)` | `DATEFROMPARTS(2025, 12, 31)` |

- The two dates are the ONLY place a period is written. Never put a month, quarter or year in a `WHERE`, an
  `ON` or `#Periods`: the dashboard changes the two dates, and the script would then return nothing.
- `@mode` stays `'total'` unless the request asks for a breakdown: "per month" → `'monthly'`,
  a "trend", or a chart that names no split, with no interval named → `'monthly'`.
- Never rename, retype, reorder or drop a parameter.
- The `CASE @mode` inside `fn_GetPeriods(...)` moves the start back to the 1st of its month, quarter or year.
  Without it the function leaves out days, and wells, whenever `@start_date` is not the 1st. Never simplify it.
- Extra parameters the request defines go after `@mode`, before `SET NOCOUNT ON;`. Invent none.
- `DROP TABLE IF EXISTS` lists every #temp table the script creates: `#Periods, #Pop, #Ranked`.

**Default period: this year.** A request about a dated event is ALWAYS limited to `@start_date` ..
`@end_date`, even when it names no period: "How many wells are completed?" means completed from
1 January to today. Only "all time", "ever" or similar words in the request remove the limit.
- A dated event is something that happened on a known date: completed (`eng_completion_date`), rig on,
  rig off, pegged. For a chart listed in the CHART BUSINESS RULES (FLAF), use the date and condition
  given there, also when the request is about something not done yet. A missed deadline is a dated
  event too, dated by the deadline itself: "missed the pegging deadline" means the deadline
  (`ex_rig_on_date - 60 days`) falls in the range.
- Work still OUTSTANDING is NOT a dated event, even when the request also mentions one that happened:
  "rig off but not completed yet" or "waiting for a rig" means every such well today, including those
  carried over from earlier years.

How to apply it:
- **A count, total or trend of a dated event**, or a specification that uses the periods: the result
  comes from `FROM #Periods p LEFT JOIN ...`, so an empty period still shows 0.
  Return `p.period_label AS [Period]`, `GROUP BY p.seq, p.period_label`, `ORDER BY p.seq`. When the
  result is also split by something else (per cluster), INNER JOIN the wells to `#Periods` and add
  that column to all three. Always LEFT JOIN the table that only supplies its name (`ref.cluster`):
  many wells have no cluster, and they must stay in the result as their own NULL row (except completed
  wells, which must have a cluster: business rules, "Well completion"). Match the event date in one of
  two ways:
  - *running total up to each period* (no breakdown asked for, "cumulative", "to date", or the
    specification says so): `<event_date> BETWEEN @start_date AND p.period_end`
  - *each period's own value* ("each month", "per quarter", "monthly trend"):
    `<event_date> BETWEEN p.period_start AND p.period_end`. For this, also carry `period_start`
    through all three SELECT lists, right after `period_label`; its value in the 'Total' row is
    `@start_date`, and the outer list writes it as
    `CASE WHEN period_start < @start_date THEN @start_date ELSE period_start END AS period_start`.
- **A list of records for a dated event** ("which wells are completed", "wells with a rig-on date"):
  filter with `<event_date> BETWEEN @start_date AND @end_date`. Do not read `#Periods` or add a
  `[Period]` column.
- **A trend, or a chart per period, for all time**: it still needs its periods. Use `#Periods` as usual and
  change only the default start, to the first event:
  `DECLARE @start_date DATE = (SELECT MIN(NULLIF(GREATEST(TRY_CAST(wm.eng_completion_date AS DATE), '1900-01-01'), '1900-01-01')) FROM [AlTasnimBI].[well].[well_master] wm);`
- **No dated event, outstanding work, or one figure or a list for all time**: include Block 1, but do not read
  `#Periods` and do not add a date filter. Examples: "how many wells are there", "wells per cluster",
  "list employees". Showing a date column does not make it an event.

## Block 2 — Clean dates

A placeholder date means "no date", so it must become NULL BEFORE the date is used. Clean each date
once, in this CROSS APPLY, and from then on use only the `d.` column, never the raw one.

```sql
CROSS APPLY (
    SELECT
        NULLIF(GREATEST(TRY_CAST(wm.rig_on_date AS DATE), '1900-01-01'), '1900-01-01') AS rig_on_date,
        NULLIF(GREATEST(TRY_CAST(wm.rig_off_date AS DATE), '1900-01-01'), '1900-01-01') AS rig_off_date,
        NULLIF(GREATEST(TRY_CAST(wm.eng_completion_date AS DATE), '1900-01-01'), '1900-01-01') AS eng_completion_date,
        NULLIF(GREATEST(TRY_CAST(wm.flaf_issue_date AS DATE), '1900-01-01'), '1900-01-01') AS flaf_issue_date,
        NULLIF(GREATEST(TRY_CAST(wm.scr_date AS DATE), '1900-01-01'), '1900-01-01') AS scr_date,
        NULLIF(GREATEST(TRY_CAST(wm.hoist_off_date AS DATE), '1900-01-01'), '1900-01-01') AS hoist_off_date,
        NULLIF(GREATEST(TRY_CAST(wm.wellpad_handover_date AS DATE), '1900-01-01'), '1900-01-01') AS wellpad_handover_date,
        NULLIF(GREATEST(TRY_CAST(wm.pegged_date AS DATE), '1900-01-01'), '1900-01-01') AS pegged_date
) d
```

- Keep only the dates the script needs, and change `wm` to the alias of the table that holds them.
- A date is empty when it is 1900-01-01 OR EARLIER (`0001-01-01`, mistyped years such as `0026-08-04`).
  `GREATEST` raises every earlier date to 1900-01-01, and `NULLIF` then turns that into NULL.
- This is the ONLY form, for EVERY date column in any table, listed above or not:
  `NULLIF(GREATEST(TRY_CAST(wm.x AS DATE), '1900-01-01'), '1900-01-01') AS x`. Never clean a date with `CASE` or in any other way.
- Cleaning is not filtering. It never removes a row, so do not add `IS NOT NULL` because of it.

## Block 3 — Cluster and plant filter

```sql
      (@cluster IS NULL
       OR LTRIM(RTRIM(@cluster)) = N''
       OR LOWER(LTRIM(RTRIM(@cluster))) IN (N'all', N'all cluster', N'all clusters')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[ref].[cluster] cl
          WHERE cl.cluster_code = wm.cluster_code
            AND LOWER(LTRIM(RTRIM(cl.cluster_name))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@cluster, N','))))
  AND (@plant IS NULL
       OR LTRIM(RTRIM(@plant)) = N''
       OR LOWER(LTRIM(RTRIM(@plant))) IN (N'all', N'all plant', N'all plants')
       OR EXISTS (
          SELECT 1 FROM [AlTasnimBI].[core].[plant_description] pd
          WHERE pd.cluster_code = wm.cluster_code
            AND LOWER(LTRIM(RTRIM(pd.plant_description))) IN (SELECT LOWER(LTRIM(RTRIM(value))) FROM STRING_SPLIT(@plant, N','))))
```

- Change only `wm`, to the alias of the table that carries `cluster_code`. Start it with `WHERE`, or
  with `AND` after other conditions.
- Always include both halves. With the NULL defaults they change nothing.
- Apply it where the rows are first read. If that table is on the right of a LEFT JOIN, put it in the
  `ON` clause; in `WHERE` it would drop the empty periods.
- If the rows cannot be linked to a cluster, leave the filter out; the two parameters stay declared.

## Block 4 — KPI miss reason

Turns the free text in `kpi_miss_reason` into two flags, computed once per well and reused as
`k.f_issues` and `k.f_susp`.

```sql
CROSS APPLY (
    SELECT
        CASE WHEN wm.kpi_miss_reason LIKE '%awaiting handover%'
               OR wm.kpi_miss_reason LIKE '%awaiting manifold%'
               OR wm.kpi_miss_reason LIKE '%msv%'
               OR wm.kpi_miss_reason LIKE '%material availability%'
               OR wm.kpi_miss_reason LIKE '%rsr%'
               OR wm.kpi_miss_reason LIKE '%hoist delay%'
               OR wm.kpi_miss_reason LIKE '%scope change%'
               OR wm.kpi_miss_reason LIKE '%operation issue%'
               OR wm.kpi_miss_reason LIKE '%appraisal well%'
               OR wm.kpi_miss_reason LIKE '%technical issue%'
               OR wm.kpi_miss_reason LIKE '%MOC%'   -- also matches EMOC
             THEN 1 ELSE 0 END AS f_issues,
        CASE WHEN wm.kpi_miss_reason LIKE '%Suspended%' THEN 1 ELSE 0 END AS f_susp
) k
```

- Change only `wm`. Matching ignores upper/lower case in this database, so add no `LOWER()`.
- The flags label a well; they do not exclude it. Filter on them only when the request says to.
- NULL means no reason was recorded: both flags are 0. Never report it as an issue.
- In a grouped query, use `MAX(k.f_issues)` for "any" and `SUM(k.f_issues)` for "how many".

## Putting a script together

1. Block 1, complete, starting with the `-- <title>` line.
2. One #temp table per real step, built in order: `#Pop` (the wells, with Blocks 2, 3 and 4 in the
   same SELECT), then flags or ranking if the request needs them. A simple request needs no table
   beyond `#Periods`: Blocks 2 to 4 go straight into the final SELECT.
3. `CREATE CLUSTERED INDEX` on a #temp table only when a later step joins to it.
4. ONE final SELECT, last: bracketed, readable column names (`[Period]`, `[Well_Count]` — the
   request's own names when it gives them, otherwise Title_Case_With_Underscores), and a
   deterministic `ORDER BY` when it returns more than one row.

Everywhere: tables as `[AlTasnimBI].[schema].[table]`, every statement ends with `;`, short comments
only where they help a reader.

Before answering, check silently: Block 1 is complete; no raw date column is used outside Block 2;
every table that carries a `cluster_code` and supplies the rows is filtered by Block 3; Block 4 is
there if the request touches miss reasons.
