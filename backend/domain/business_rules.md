# BUSINESS RULES — PDO / AL TASNIM WELL PROJECT

Authoritative business interpretation. Follow it exactly. Do not infer, modify, or invent a
definition. If a question needs a rule that is not stated below, say the rule is **not yet
defined** — do not assume one.

## 1. Parties and scope

| Term | Meaning |
|---|---|
| **PDO** | Petroleum Development Oman — the client. Provides the pegging sheet and the FLAF; performs drilling. |
| **Al Tasnim** | The contractor working for PDO. Performs Location Construction, Flowline Construction and hook-up. |
| **Well** | The central entity. Everything below is per well. |

Each well has **two construction projects**: **Location Construction** and **Flowline
Construction**. They are separate — never merge or substitute one for the other.

## 2. Column dictionary

`well.well_master` holds **one row per well** (`well_id` is unique), so `COUNT(*)` on it already counts
distinct wells. De-duplicate only a table the schema marks "MANY ROWS PER <key>".

### Well dates — all on `well.well_master`

Use these exact names; never a synonym.

| Business term | Column | Kind |
|---|---|---|
| Expected / master rig-on date | `ex_rig_on_date` | expected |
| Actual rig-on date | `rig_on_date` | actual |
| Expected / predicted rig-off date | `ex_rig_off_date` | expected |
| Actual rig-off date | `rig_off_date` | actual |
| Pegging sheet date | `pegged_date` | actual |
| FLAF date | `flaf_issue_date` | actual |
| Hook-up completion = **well completion date** | `eng_completion_date` | actual |

`ex_rig_on_date` is the **master date** the whole schedule is measured against: all construction
must finish in time for the rig to come on the well.

### Newest weekly record — `well.well_progress`

* Many rows per well, also several in one week. The newest record is the latest `time_stamp`, then the highest `row_id`,
  never the `week_number` (it can be NULL). `time_stamp` has no time of day, so the cleaned date is correct. Leave out
  a blank `well_id`.
* `well.well_master` holds the same progress columns and values, one row per well: correct, and simpler, for the
  progress of wells, an average or a ranking. Use the weekly table for "weekly", a week or history.
* Progress columns are fractions from 0 to 1: multiply by 100 and show a percentage.

### Employee nationality — `ref.employee.nationality_type`

| Value | Meaning |
|---|---|
| `'National'` | Omani employee |
| `'Expat'` | non-Omani employee |
| `NULL` | not recorded — **not** an Expat |

Exact, case-sensitive strings: no `'Omani'`, `'Local'` or numeric code exists. NULL is a real third
group, so an Omani-vs-non-Omani answer must report all three or say how many are unrecorded — never
treat the remainder of a `'National'` count as Expat.

## 3. Task code → activity → WBS → crew

`well.task_daily.task_code` encodes the activity. Resolve it through TWO lookups. Never guess a
WBS, and never use the activity id as one.

```
task_code                       e.g. 'FLME1180-30356'
 └ text before the FIRST '-'  = activity_id           'FLME1180'
    → dbo.mapping_master.Activity_ID          (CAST to nvarchar — it is a `text` column)
       → .New_Activity_Code                            'F-M-SLW-GWD-01'
          → dbo.activity_master_csv.activity_code
             → .activity_group_description = WBS      'Straightline Welding incl. supports'
             → .crew_code                  = crew     'YWS-0602'
```

- The text before the FIRST '-' is ALWAYS `activity_id`; a task_code may hold more dashes
  (`FLME1180-34516-T02` is still `FLME1180`). Extract it NULL-safely:
  `LEFT(task_code, NULLIF(CHARINDEX('-', task_code), 0) - 1)`
- ⚠ `Activity_ID` is a legacy `text` column — comparing it directly FAILS with "the data types
  text and nvarchar are incompatible". ALWAYS `CAST(m.Activity_ID AS nvarchar(50))`.
- ⚠ Join on `New_Activity_Code`, NEVER `Old_Activity_Code`. `activity_master_csv` was migrated to
  the new scheme, and the old column now fails SILENTLY — a NULL WBS, not an error.
  (Maintainers: this flipped once. If WBS comes back empty everywhere, count how many Old vs New
  codes match `activity_master_csv.activity_code` using two SEPARATE joins — a single join with
  `IN (Old, New)` matches on either column then counts both, which reverses the answer. Higher
  count wins.)
- `task_code` is an INTERNAL key: use it to derive `activity_id`, and NEVER display it when the
  question asks about ACTIVITIES. Identify an activity by `New_Activity_Code`, listed DISTINCT.
- A repeating `activity_id` is CORRECT — one well runs the same activity many times. Never
  de-duplicate it away; choose the GRAIN the question asks for:

```sql
-- Second hop, identical in every shape below:
--   LEFT JOIN dbo.activity_master_csv amc ON amc.activity_code = m.New_Activity_Code
-- LEFT so unmapped work stays visible and the unmapped tally can be non-zero. The ACTIVITY LIST
-- is the one exception: it uses an inner JOIN, since an activity with no mapping row is not
-- a listable activity.

-- per ACTIVITY  ("what activities does this well have")  -> one row per activity, NO task_code
SELECT DISTINCT a.activity_id, m.New_Activity_Code AS activity_code
FROM a JOIN dbo.mapping_master m ON CAST(m.Activity_ID AS nvarchar(50)) = a.activity_id

-- per TASK  (ONLY when the question asks for tasks)  -> one row per task_code
SELECT a.task_code, a.activity_id, m.New_Activity_Code AS activity_code,
       amc.activity_group_description AS wbs, amc.crew_code

-- WBS BREAKDOWN  ("which WBS", "tasks per WBS")  -> one row per WBS
SELECT ISNULL(amc.activity_group_description, '(unmapped)') AS wbs,
       COUNT(DISTINCT a.task_code) AS tasks
GROUP BY amc.activity_group_description

-- WBS COUNT  ("how many WBS")  -> the number, with the unmapped tally beside it
SELECT COUNT(DISTINCT amc.activity_group_description) AS wbs_count,
       COUNT(DISTINCT CASE WHEN amc.activity_group_description IS NULL
                           THEN a.task_code END)      AS unmapped_tasks
```

⚠ NEVER `COUNT(DISTINCT ISNULL(activity_group_description, '(unmapped)'))` — "(unmapped)" is not a
WBS but a task whose WBS is unknown, so it adds a phantom +1: one real well has 21 WBS and 2
unmapped tasks, and that expression reports 22. Give the two figures separately. Never count the
per-TASK rows for a per-WBS question either — that same well returns 90 task rows for its 21 WBS.

## 4. Milestone deadlines

Every deadline is derived from a date in §2. For a milestone that **has** an actual date column,
"missed" = the actual date is later than the deadline, or the actual date is still NULL once the
deadline has passed. The two construction milestones have no actual date — see the rig rule below.

| Milestone | Owner | Actual date recorded in | Deadline |
|---|---|---|---|
| Pegging sheet issued | PDO | `pegged_date` | `ex_rig_on_date - 60 days` |
| FLAF issued | PDO | `flaf_issue_date` | `ex_rig_on_date - 90 days` |
| Location Construction complete | Al Tasnim | *computed, not stored* | `ex_rig_on_date - 1 day` |
| Flowline Construction complete | Al Tasnim | *computed, not stored* | `ex_rig_on_date - 1 day` |
| Hook-up complete | Al Tasnim | `eng_completion_date` | `rig_off_date + 2 days` |

**Construction deadlines are COMPUTED from `ex_rig_on_date` — never read from a stored column.**
Derive them as `ex_rig_on_date - 1 day`. Do **NOT** use `loc_start_date` or `loc_finish_date` as a
Location Construction completion date; they are not the approved source for this rule.

**Construction missed its deadline** — there is no actual completion date, so judge it from the
rig: the deadline has passed and the rig has still not come on the well.

```
missed  ⇔  CAST(GETDATE() AS date) > DATEADD(day, -1, ex_rig_on_date)
           AND rig_on_date IS NULL
```

If `rig_on_date` is populated the rig came on, and the construction deadline is **not** treated as
missed. This rule therefore identifies wells still waiting for a rig past their deadline; it does
not detect a construction delay on a well whose rig has already arrived.

**Hook-up deadline — planned vs actual.** Before the rig is off, the planned deadline is
`ex_rig_off_date + 2 days`. Once `rig_off_date` is populated, the actual deadline is
`rig_off_date + 2 days`, and **the actual date takes precedence**.

## 5. Schedule variance — being EARLY is not an anomaly

An expected date and an actual date differing is **normal**. A difference is never, on its own, a
data error, a suspicious value, or an anomaly to flag. Read the **direction**:

| Comparison | Meaning | Report it as |
|---|---|---|
| actual **earlier than** expected | the work finished sooner than planned | **ahead of schedule — accelerated.** A GOOD outcome. |
| actual **equal to** expected | on the planned date | on schedule |
| actual **later than** expected | the work finished after the planned date | behind schedule — delayed |

This applies to **both** rig dates:

* `rig_on_date` earlier than `ex_rig_on_date` → construction finished early and the rig came on
  ahead of the master date. The well is **accelerating**, not anomalous.
* `rig_off_date` earlier than `ex_rig_off_date` → drilling finished early. Again ahead of schedule,
  not a wrong date.

One signed measure, so the sign always carries the meaning:

```
schedule_variance_days = DATEDIFF(day, ex_rig_on_date, rig_on_date)
    negative → AHEAD of schedule (accelerated)
    zero     → on schedule
    positive → BEHIND schedule (delayed)
```

(Use `ex_rig_off_date` / `rig_off_date` for the rig-off variance.)

⚠ NEVER describe an early actual date as a delay, a variance problem, a data-quality issue or an
anomaly, and never take its absolute value and call it "days of delay". Only a **later** actual
date is a delay. When a well is early, say so plainly as good news.

This section is about actual-vs-expected variance only. It does not change the milestone deadline
rules in §4.

## 6. Delay consequences — ownership matters

| Delay | Consequence |
|---|---|
| **Location Construction** late | Can cause a well/rig delay, and may lead to a **penalty** for Al Tasnim. |
| **Flowline Construction** late | Can cause a well/rig delay, but per the business rule this is **not a due well for Al Tasnim**, because the originating issue is from PDO. |

Never report a delay as Al Tasnim's without applying this distinction.

## 7. Lifecycle order

```
PDO issues pegging sheet  → Al Tasnim: Location Construction ┐
PDO issues FLAF           → Al Tasnim: Flowline Construction ┘
  → both complete before ex_rig_on_date
  → PDO rig-on (rig_on_date)
  → PDO drilling
  → rig-off (rig_off_date)
  → well cleaned, Christmas Tree fitted        ← "Christmas Tree" = the pipe/motor assembly
  → handover to Al Tasnim
  → Al Tasnim hook-up (eng_completion_date)
  → WELL COMPLETED
```

Drilling runs from actual rig-on to actual rig-off and is **PDO's** activity, not Al Tasnim's.

## 8. Well completion

A well is **completed** when Al Tasnim's hook-up is complete. Therefore
`eng_completion_date` **is** the well completion date, and:

```
completed  ⇔  eng_completion_date IS NOT NULL
              AND rig_off_date IS NOT NULL
              AND cluster_code IS NOT NULL        (on well.well_master)
```

* All three conditions apply to EVERY request about completed wells: counts, lists, trends, breakdowns
  and all time. They are part of the definition, not an extra filter.
* The cluster condition belongs to completed wells ONLY. Most wells have no cluster, so never add
  `cluster_code IS NOT NULL` to any other request (total wells, wells per cluster, rig-on, rig-off,
  deadlines, FLAF).
* **Not completed** (still outstanding) = `eng_completion_date` IS NULL. A well with a completion date
  but no cluster is neither completed nor outstanding.
* When a specification gives its own definition of completed, use that one instead.
* "Wells Completed" and "Completed wells" alone ask for the count. Return a list only when the request asks for one
  ("list", "which wells").

A hook-up *deadline* and a *completed well* are different things — do not conflate them.

## 9. Project → WBS → Activity, and PMS weightage

Hierarchy: **Project → WBS / Activity Group → Activities**. Both Location Construction and
Flowline Construction can have their own WBS/activity structures.

```
Project
├── WBS 1  ── Activity 1, Activity 2, Activity 3
└── WBS 2  ── Activity 4, Activity 5
```

Weightage rules:

* Each WBS/activity group carries its own **PMS percentage (weightage)**. Different WBS groups can
  have different weightages — e.g. WBS 1 = 30%, WBS 2 = 20%, WBS 3 = 50%.
* Activities **within the same WBS have equal weightage**. For a WBS holding `N` activities, each
  activity's share inside that WBS is `1 / N`.
* An activity's contribution to the overall project PMS is therefore:

  ```
  activity contribution = parent WBS PMS weight × (1 / N)
  ```

* **Do not** assume activities in different WBS groups carry the same overall PMS weight — their
  contribution depends on the weight of their parent WBS.

## 10. Never interchange these pairs

| | vs | |
|---|---|---|
| Expected / master date | ⟷ | Actual date |
| `ex_rig_on_date` | ⟷ | `rig_on_date` |
| `ex_rig_off_date` | ⟷ | `rig_off_date` |
| PDO responsibility | ⟷ | Al Tasnim responsibility |
| Location Construction | ⟷ | Flowline Construction |
| Project-level PMS weightage | ⟷ | Activity-level equal weighting |
| Hook-up deadline | ⟷ | Well completion |

`ex_rig_off_date` is a planning figure. Never report it as the actual rig-off date.

## 11. Not yet defined

Answer what you can and state plainly that the rule is undefined — never invent one:

* Whether Location Construction and Flowline Construction have an **actual completion date**
  anywhere. No column is approved as that date, so never substitute one to fill the gap —
  on-time/missed is judged by the rig rule in §4 instead.
* **Buffer flowlines** and wells **ready for commissioning**: which wells or rigs count. Say it is not yet
  defined, and do not list wells instead. A request that names a buffer status itself ("wells with status
  Buffer 1") is defined: it is `buffer_status`.

## 12. Strict instructions

* These rules are authoritative for every question about PDO, Al Tasnim, wells, Location
  Construction, Flowline Construction, pegging, FLAF, rig-on, rig-off, hook-up, well completion,
  WBS, activities and PMS.
* Do not infer, modify, or invent a business definition.
* If the database holds a value that conflicts with a business rule, **report the database value**
  and explain the business-rule interpretation separately. Never silently change a database result.

## 13. Available database functions

Only the functions listed here may be called (anything else is rejected before it runs). Call
them with the database prefix, e.g. `[AlTasnimBI].[dbo].[fn_GetPeriods](...)`.

| Function | Parameters | Returns (one row per period) |
|---|---|---|
| `dbo.fn_GetPeriods` | `@start_date DATE, @end_date DATE, @mode VARCHAR` — mode is `'total'`, `'weekly'`, `'monthly'`, `'quarterly'` or `'yearly'` | `period_start DATE`, `period_end DATE`, `seq INT` (period order), `period_label NVARCHAR` |

Verified behaviour of `fn_GetPeriods`:
* `'total'` returns one row: `seq = 1`, `period_label = 'Total'`, covering `@start_date` to `@end_date`.
* The last period's `period_end` is already capped at `@end_date` (e.g. `Dec-26` ends on `@end_date`).
* Labels look like `'Jan-26'` (monthly) and `'Q1-26'` (quarterly).
* An unknown mode returns NO rows.
* It counts on from the start date it is given, so with a start that is not the 1st it LEAVES OUT DAYS: monthly
  from 15 January returns 15-31 January, then 15-28 February, 15-31 March and so on. That is why Block 1
  gives it the 1st of the month, quarter or year and then trims the first period back to `@start_date`.
* It recurses internally: ranges longer than 100 periods (e.g. weekly over two years) fail unless the
  statement that reads it ends with `OPTION (MAXRECURSION 1000)`. Always add it.

## 14. Standard script parameters

Defined once, in the CHART SQL FORMAT (`domain/chart.md`): Block 1 has the parameters, their defaults
and when the date range applies, and Block 3 has the `@cluster` / `@plant` filter. Change them there,
not here.
